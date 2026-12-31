/* SPDX-License-Identifier: GPL-2.0-only */
/* The controller binds each permission to the current neighbours of the two
 * managed bridges. A single nft transaction replaces both address families. */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <ifaddrs.h>
#include <linux/rtnetlink.h>
#include <net/if.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include "trust.h"

static volatile sig_atomic_t stopping;

static void stop(int sig)
{
	(void)sig;
	stopping = 1;
}

int64_t monotime(void)
{
	struct timespec now;
	if (clock_gettime(CLOCK_MONOTONIC, &now))
		_exit(1);
	return (int64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

static bool parse_mac(const char *s, uint8_t *mac)
{
	static const uint8_t zero[6];
	for (int i = 0; i < 6; i++, s += 3) {
		unsigned int value;
		if ((i < 5 && s[2] != ':') || strspn(s, "0123456789ABCDEFabcdef") != 2 ||
		    sscanf(s, "%2x", &value) != 1)
			return false;
		mac[i] = value;
	}
	return !(mac[0] & 1) && memcmp(mac, zero, 6);
}

static bool parse_policy(struct policy *cfg, int count, char **values)
{
	if (count < 1 || count > MAX_PAIRS)
		return false;
	cfg->count = count;
	for (int i = 0; i < count; i++) {
		struct grant *g = &cfg->pair[i];
		if (strlen(values[i]) != 35 || values[i][17] != ',' ||
		    !parse_mac(values[i], g->side[MAIN].mac) ||
		    !parse_mac(values[i]+18, g->side[IOT].mac) ||
		    !memcmp(g->side[MAIN].mac, g->side[IOT].mac, 6))
			return false;
		for (int k = 0; k < i; k++)
			if (!memcmp(&cfg->pair[k], g, sizeof(*g)))
				return false;
	}
	return true;
}

/* Only accept current on-link addresses. Never learn from arbitrary DNS RRs,
 * link-local aliases, the router itself or a different segment. */
static bool local_host(struct ifaddrs *all, const char *br, int family, const void *addr)
{
	bool match = false;
	for (struct ifaddrs *a = all; a; a = a->ifa_next) {
		if (!a->ifa_addr || a->ifa_addr->sa_family != family || !a->ifa_netmask)
			continue;
		bool same = !strcmp(a->ifa_name, br) && (a->ifa_flags & IFF_UP);
		if (family == AF_INET) {
			uint32_t v, local = ((struct sockaddr_in *)a->ifa_addr)->sin_addr.s_addr;
			uint32_t mask = ((struct sockaddr_in *)a->ifa_netmask)->sin_addr.s_addr;
			memcpy(&v, addr, 4);
			if (v == local || !v || ntohl(v) >= 0xe0000000u ||
			    (ntohl(v) >> 24) == 127 || (ntohl(v) >> 16) == 0xa9fe)
				return false;
			if (same && mask && (v & mask) == (local & mask) &&
			    (v & ~mask) && (v | mask) != UINT32_MAX)
				match = true;
		} else {
			const uint8_t *p = addr;
			const struct in6_addr *ip = &((struct sockaddr_in6 *)a->ifa_addr)->sin6_addr;
			if (!memcmp(ip, addr, 16) || ((p[0] & 0xfe) != 0xfc && (p[0] & 0xe0) != 0x20))
				return false;
			if (same && !memcmp(ip, addr, 8))
				match = true;
		}
	}
	return match;
}

static void learn(struct policy *p, const unsigned *index, struct ifaddrs *ifs,
		  struct nlmsghdr *h)
{
	if (h->nlmsg_type != RTM_NEWNEIGH || h->nlmsg_len < NLMSG_LENGTH(sizeof(struct ndmsg)))
		return;
	struct ndmsg *nd = NLMSG_DATA(h);
	unsigned dev = nd->ndm_ifindex;
	int side = dev == index[MAIN] ? MAIN : dev == index[IOT] ? IOT : -1;
	if (side < 0 || (nd->ndm_family != AF_INET && nd->ndm_family != AF_INET6) ||
	    !(nd->ndm_state & (NUD_REACHABLE|NUD_STALE|NUD_DELAY|NUD_PROBE|NUD_PERMANENT)) ||
	    nd->ndm_flags & NTF_PROXY)
		return;

	int left = NLMSG_PAYLOAD(h, sizeof(*nd));
	struct rtattr *r = (struct rtattr *)((char *)nd + NLMSG_ALIGN(sizeof(*nd)));
	const void *ip = NULL, *mac = NULL;
	size_t alen = nd->ndm_family == AF_INET ? 4 : 16;
	for (; RTA_OK(r, left); r = RTA_NEXT(r, left)) {
		if (r->rta_type == NDA_DST && RTA_PAYLOAD(r) == alen)
			ip = RTA_DATA(r);
		else if (r->rta_type == NDA_LLADDR && RTA_PAYLOAD(r) == 6)
			mac = RTA_DATA(r);
	}
	if (!mac || !ip || !local_host(ifs, side == MAIN ? MAIN_BR : IOT_BR, nd->ndm_family, ip))
		return;
	for (unsigned i = 0; i < p->count; i++) {
		struct endpoint *e = &p->pair[i].side[side];
		if (memcmp(e->mac, mac, 6))
			continue;
		if (alen == 4 && e->n4 < MAX_ADDRS)
			memcpy(&e->v4[e->n4++], ip, alen);
		if (alen == 16 && e->n6 < MAX_ADDRS)
			memcpy(&e->v6[e->n6++], ip, alen);
	}
}

static bool snapshot(struct policy *p, const unsigned *index)
{
	struct {
		struct nlmsghdr header;
		struct ndmsg payload;
	} req = { .header = { .nlmsg_len = NLMSG_LENGTH(sizeof(struct ndmsg)),
				.nlmsg_type = RTM_GETNEIGH, .nlmsg_flags = NLM_F_REQUEST|NLM_F_DUMP,
				.nlmsg_seq = 1 }, .payload = { .ndm_family = AF_UNSPEC } };
	struct timeval timeout = { .tv_sec = 1 };
	struct ifaddrs *addrs = NULL;
	bool ok = false;
	int fd = socket(AF_NETLINK, SOCK_RAW|SOCK_CLOEXEC, NETLINK_ROUTE);
	if (fd < 0)
		return false;
	if (setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)) ||
	    getifaddrs(&addrs) || send(fd, &req, sizeof(req), 0) != sizeof(req))
		goto done;
	for (;;) {
		union { struct nlmsghdr header; char buf[32768]; } msg;
		struct sockaddr_nl source = {};
		socklen_t len = sizeof(source);
		ssize_t n = recvfrom(fd, msg.buf, sizeof(msg.buf), MSG_TRUNC,
				     (struct sockaddr *)&source, &len);
		if (n <= 0 || n > (ssize_t)sizeof(msg.buf) || source.nl_pid)
			break;
		for (struct nlmsghdr *h = &msg.header; NLMSG_OK(h, n); h = NLMSG_NEXT(h, n)) {
			if (h->nlmsg_seq != 1 || h->nlmsg_type == NLMSG_ERROR ||
			    (h->nlmsg_flags & NLM_F_DUMP_INTR))
				goto done;
			if (h->nlmsg_type == NLMSG_DONE) {
				int code = 0;
				if (NLMSG_PAYLOAD(h, 0) >= sizeof(code))
					memcpy(&code, NLMSG_DATA(h), sizeof(code));
				ok = code == 0;
				goto done;
			}
			learn(p, index, addrs, h);
		}
	}
done:
	if (addrs)
		freeifaddrs(addrs);
	close(fd);
	return ok;
}

enum table { ACCESS, PAIRS, PEERS };
static void emit(FILE *out, const struct policy *p, int family, enum table kind)
{
	static const char *sets[] = {
		"inet fw4 ln6001_trust", "bridge ln6001_trust pairs", "bridge ln6001_trust peers"
	};
	const char *sep = "";
	for (unsigned i = 0; i < p->count; i++) {
		const struct endpoint *c = &p->pair[i].side[MAIN], *d = &p->pair[i].side[IOT];
		int nc = family == AF_INET ? c->n4 : c->n6;
		int nd = family == AF_INET ? d->n4 : d->n6;
		for (int a = 0; a < nc; a++) for (int b = 0; b < nd; b++) {
			char ca[INET6_ADDRSTRLEN], da[INET6_ADDRSTRLEN];
			inet_ntop(family, family == AF_INET ? (void *)&c->v4[a] : (void *)&c->v6[a], ca, sizeof(ca));
			inet_ntop(family, family == AF_INET ? (void *)&d->v4[b] : (void *)&d->v6[b], da, sizeof(da));
			if (!strcmp(ca, da))
				continue;
			if (!*sep)
				fprintf(out, "add element %s%d { ", sets[kind], family == AF_INET ? 4 : 6);
			for (int dir = 0; dir < N_SIDES; dir++) {
				const uint8_t *m = p->pair[i].side[dir].mac;
				fputs(sep, out);
				if (kind != PAIRS)
					fprintf(out, "%02x:%02x:%02x:%02x:%02x:%02x . ",
						m[0], m[1], m[2], m[3], m[4], m[5]);
				fprintf(out, "%s . %s", dir ? da : ca, dir ? ca : da);
				sep = ", ";
			}
		}
	}
	if (*sep)
		fputs(" }\n", out);
}

static bool apply(const struct policy *p)
{
	static bool bridge_ready;
	int fds[2], status;
	if (pipe2(fds, O_CLOEXEC))
		return false;
	pid_t pid = fork();
	if (!pid) {
		if (dup2(fds[0], STDIN_FILENO) < 0)
			_exit(1);
		close(fds[0]);
		close(fds[1]);
		alarm(2);
		execl("/usr/sbin/nft", "nft", "-f", "-", (char *)NULL);
		_exit(1);
	}
	close(fds[0]);
	if (pid < 0) {
		close(fds[1]);
		return false;
	}
	FILE *out = fdopen(fds[1], "w");
	bool valid = false;
	if (out) {
		fputs("flush set inet fw4 ln6001_trust4\nflush set inet fw4 ln6001_trust6\n", out);
		if (p) {
			if (!bridge_ready)
				fputs("destroy table bridge ln6001_trust\n"
				      "include \"/usr/share/nftables.d/ln6001/trust.nft\"\n", out);
			else
				fputs("flush set bridge ln6001_trust pairs4\n"
				      "flush set bridge ln6001_trust peers4\n"
				      "flush set bridge ln6001_trust pairs6\n"
				      "flush set bridge ln6001_trust peers6\n", out);
			for (int kind = ACCESS; kind <= PEERS; kind++) {
				emit(out, p, AF_INET, kind);
				emit(out, p, AF_INET6, kind);
			}
		} else {
			fputs("destroy table bridge ln6001_trust\n", out);
		}
		valid = !ferror(out);
		if (fclose(out))
			valid = false;
	} else {
		close(fds[1]);
	}
	while (waitpid(pid, &status, 0) < 0)
		if (errno != EINTR)
			return false;
	valid = valid && WIFEXITED(status) && !WEXITSTATUS(status);
	bridge_ready = valid && p;
	return valid;
}

static int watch(void)
{
	struct sockaddr_nl addr = { .nl_family = AF_NETLINK,
		.nl_groups = RTMGRP_NEIGH|RTMGRP_LINK|RTMGRP_IPV4_IFADDR|RTMGRP_IPV6_IFADDR };
	int fd = socket(AF_NETLINK, SOCK_RAW|SOCK_CLOEXEC|SOCK_NONBLOCK, NETLINK_ROUTE);
	if (fd >= 0 && bind(fd, (struct sockaddr *)&addr, sizeof(addr))) {
		close(fd);
		fd = -1;
	}
	return fd;
}

static int open_discovery(const unsigned *index, int monitor, pid_t *worker)
{
	int pair[2];
	if (socketpair(AF_UNIX, SOCK_SEQPACKET|SOCK_CLOEXEC, 0, pair))
		return -1;
	pid_t pid = fork();
	if (!pid) {
		close(pair[0]);
		close(monitor);
		signal(SIGTERM, SIG_DFL);
		signal(SIGINT, SIG_DFL);
		discovery(pair[1], index[MAIN], index[IOT]);
		_exit(1);
	}
	close(pair[1]);
	if (pid < 0) {
		close(pair[0]);
		return -1;
	}
	*worker = pid;
	return pair[0];
}

static void close_discovery(int *fd, pid_t *worker)
{
	if (*fd >= 0) {
		close(*fd);
		*fd = -1;
	}
	if (*worker > 0) {
		kill(*worker, SIGTERM);
		while (waitpid(*worker, NULL, 0) < 0 && errno == EINTR) {}
		*worker = 0;
	}
}

int main(int argc, char **argv)
{
	struct policy config = {}, last = {};
	unsigned int previous[N_SIDES] = {};
	struct sigaction action = { .sa_handler = stop };
	bool dirty = true;
	int64_t refresh = 0, sampled = 0;
	pid_t worker = 0;
	int channel = -1;

	signal(SIGPIPE, SIG_IGN);
	if (argc == 2 && !strcmp(argv[1],"clear"))
		return apply(NULL) ? 0 : 1;
	if (argc < 3 || (strcmp(argv[1], "0") && strcmp(argv[1], "1")) ||
	    !parse_policy(&config, argc-2, &argv[2]))
		return 2;

	sigaction(SIGTERM, &action, NULL);
	sigaction(SIGINT, &action, NULL);
	int monitor = watch();
	if (monitor < 0)
		return 1;
	while (!stopping) {
		int64_t now = monotime();
		if (now >= refresh || (dirty && now-sampled >= 150)) {
			struct policy live = config;
			unsigned int index[] = { if_nametoindex(MAIN_BR), if_nametoindex(IOT_BR) };
			bool changed = memcmp(index, previous, sizeof(index)) != 0;
			bool ready = index[MAIN] && index[IOT] && snapshot(&live, index);
			if (!ready)
				memset(&live, 0, sizeof(live));
			if (changed || !ready)
				close_discovery(&channel, &worker);
			if (now >= refresh || changed || memcmp(&live, &last, sizeof(live))) {
				if (stopping)
					break;
				if (!apply(&live)) {
					close_discovery(&channel, &worker);
					apply(NULL);
					refresh = now + 1000;
					memset(&last, 0, sizeof(last));
				} else {
					if (ready && *argv[1] == '1') {
						if (channel < 0)
							channel = open_discovery(index, monitor, &worker);
						if (channel >= 0 && send(channel, &live, sizeof(live),
						    MSG_DONTWAIT|MSG_NOSIGNAL) != sizeof(live))
							close_discovery(&channel, &worker);
					}
					last = live;
					refresh = now + REFRESH_MS;
				}
			}
			memcpy(previous, index, sizeof(index));
			sampled = now;
			dirty = false;
		}

		int64_t due = dirty && sampled+150 < refresh ? sampled+150 : refresh;
		int wait = (int)(due - monotime());
		struct pollfd fds[2] = { { monitor, POLLIN, 0 }, { channel, 0, 0 } };
		if (poll(fds, 2, wait > 0 ? wait : 0) < 0 && errno != EINTR)
			break;
		if (fds[1].revents)
			close_discovery(&channel, &worker);
		if (fds[0].revents) {
			char buf[8192];
			for (int n = 0; n < 64 && recv(monitor, buf, sizeof(buf), MSG_DONTWAIT) > 0; n++) {}
			dirty = true;
		}
	}
	close_discovery(&channel, &worker);
	close(monitor);
	apply(NULL);
	return stopping ? 0 : 1;
}
