/* SPDX-License-Identifier: GPL-2.0-only */
/* Answer only a paired controller's recent browse. The DNS-SD records are
 * rebuilt locally. IP multicast is delivered to a single link-layer peer,
 * as with multicast-to-unicast on Wi-Fi. No packets are bridged. */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <grp.h>
#include <ifaddrs.h>
#include <linux/filter.h>
#include <linux/if_packet.h>
#include <linux/virtio_net.h>
#include <linux/if_ether.h>
#include <net/if.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <unistd.h>
#include "trust.h"
#include "bonjour.h"

enum { V4, V6, FAMILIES, WINDOW_MS = 3000, MAX_DNS = 1400, MAX_RX = 9000 };
struct link {
	int fd, tx;
	unsigned index;
	int family;
	unsigned char local[16], group[16];
};
struct browse {
	int64_t until[SERVICES], next[SERVICES];
};

static uint16_t word(const unsigned char *p)
{
	return (p[0] << 8) | p[1];
}

static void put16(unsigned char *p, unsigned n)
{
	p[0] = n >> 8;
	p[1] = n;
}

static uint32_t sum(uint32_t s, const unsigned char *p, size_t n)
{
	for (; n >= 2; n -= 2, p += 2)
		s += word(p);
	if (n)
		s += p[0] << 8;
	return s;
}

static uint16_t finish(uint32_t s)
{
	while (s >> 16)
		s = (s & 65535) + (s >> 16);
	return (uint16_t)~s;
}

static uint32_t pseudo(int family, const unsigned char *packet, size_t n)
{
	uint32_t s = IPPROTO_UDP + n;
	return family == V4 ? sum(s, packet + 12, 8) : sum(s, packet + 8, 32);
}

static uint16_t udp_sum(int family, const unsigned char *packet, const unsigned char *udp, size_t n)
{
	return finish(sum(pseudo(family, packet, n), udp, n));
}

static bool configure(struct link *l, unsigned index, int family)
{
	int proto = htons(family == V4 ? ETH_P_IP : ETH_P_IPV6);
	struct sockaddr_ll sa = { .sll_family = AF_PACKET, .sll_ifindex = index, .sll_protocol = proto };
	struct packet_mreq group = { .mr_ifindex = index, .mr_type = PACKET_MR_MULTICAST, .mr_alen = 6 };
	static const unsigned char m4[] = { 1, 0, 0x5e, 0, 0, 0xfb }, m6[] = { 0x33, 0x33, 0, 0, 0, 0xfb };
	unsigned hlen = family == V4 ? 20 : 40;
	/* Ignore all but standard mDNS datagrams. No fragments or extension headers. */
	struct sock_filter filter[] = {
		BPF_STMT(BPF_LD|BPF_B|BPF_ABS, ETH_HLEN + (family == V4 ? 9 : 6)),
		BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K, IPPROTO_UDP, 0, 3),
		BPF_STMT(BPF_LD|BPF_W|BPF_ABS, ETH_HLEN + hlen),
		BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K, (5353u << 16) | 5353u, 0, 1),
		BPF_STMT(BPF_RET|BPF_K, 0xffff),
		BPF_STMT(BPF_RET|BPF_K, 0)
	};
	struct sock_fprog prog = { .len = sizeof(filter)/sizeof(filter[0]), .filter = filter };
	int lock = 1;
	l->index = index;
	l->family = family;
	inet_pton(family == V4 ? AF_INET : AF_INET6, family == V4 ? "224.0.0.251" : "ff02::fb", l->group);
	memcpy(group.mr_address, family == V4 ? m4 : m6, 6);
	l->tx = socket(AF_PACKET, SOCK_DGRAM|SOCK_CLOEXEC|SOCK_NONBLOCK, 0);
	l->fd = socket(AF_PACKET, SOCK_RAW|SOCK_CLOEXEC|SOCK_NONBLOCK, 0);
	return l->tx >= 0 && l->fd >= 0 &&
		!setsockopt(l->fd, SOL_PACKET, PACKET_VNET_HDR, &lock, sizeof(lock)) &&
		!setsockopt(l->fd, SOL_SOCKET, SO_ATTACH_FILTER, &prog, sizeof(prog)) &&
		!setsockopt(l->fd, SOL_SOCKET, SO_LOCK_FILTER, &lock, sizeof(lock)) &&
		!bind(l->fd, (struct sockaddr *)&sa, sizeof(sa)) &&
		!setsockopt(l->fd, SOL_PACKET, PACKET_ADD_MEMBERSHIP, &group, sizeof(group));
}

static void addresses(struct link links[N_SIDES][FAMILIES])
{
	struct ifaddrs *all = NULL;
	for (int i = 0; i < N_SIDES; i++)
		for (int j = 0; j < FAMILIES; j++)
			memset(links[i][j].local, 0, 16);
	if (getifaddrs(&all))
		return;
	for (struct ifaddrs *a = all; a; a = a->ifa_next) {
		if (!a->ifa_addr || !(a->ifa_flags & IFF_UP))
			continue;
		int side = !strcmp(a->ifa_name, MAIN_BR) ? MAIN : !strcmp(a->ifa_name, IOT_BR) ? IOT : -1;
		if (side < 0)
			continue;
		if (a->ifa_addr->sa_family == AF_INET)
			memcpy(links[side][V4].local, &((struct sockaddr_in *)a->ifa_addr)->sin_addr, 4);
		if (a->ifa_addr->sa_family == AF_INET6) {
			struct in6_addr *ip = &((struct sockaddr_in6 *)a->ifa_addr)->sin6_addr;
			if (IN6_IS_ADDR_LINKLOCAL(ip))
				memcpy(links[side][V6].local, ip, 16);
		}
	}
	freeifaddrs(all);
}

static void deliver(const struct link *l, const uint8_t *peer, const unsigned char *msg, size_t n)
{
	unsigned char frame[48+MAX_DNS] = {};
	bool v6 = l->family == V6;
	struct sockaddr_ll sa = {
		.sll_family = AF_PACKET, .sll_ifindex = l->index, .sll_halen = 6,
		.sll_protocol = htons(v6 ? ETH_P_IPV6 : ETH_P_IP)
	};
	size_t hlen = v6 ? 40 : 20;
	unsigned char *udp = frame + hlen;
	static const unsigned char zero[16];
	if (!n || n > MAX_DNS || !memcmp(l->local, zero, 16))
		return;
	memcpy(sa.sll_addr, peer, 6);
	if (v6) {
		frame[0] = 0x60;
		put16(frame+4, n+8);
		frame[6] = IPPROTO_UDP;
		frame[7] = 255;
		memcpy(frame+8, l->local, 16);
		memcpy(frame+24, l->group, 16);
	} else {
		frame[0] = 0x45;
		put16(frame+2, n+28);
		put16(frame+6, 0x4000);
		frame[8] = 255;
		frame[9] = IPPROTO_UDP;
		memcpy(frame+12, l->local, 4);
		memcpy(frame+16, l->group, 4);
		put16(frame+10, finish(sum(0, frame, 20)));
	}
	put16(udp, 5353);
	put16(udp+2, 5353);
	put16(udp+4, n+8);
	memcpy(udp+8, msg, n);
	uint16_t csum = udp_sum(l->family, frame, udp, n+8);
	put16(udp+6, csum ? csum : 0xffff);
	sendto(l->tx, frame, hlen+n+8, MSG_DONTWAIT, (struct sockaddr *)&sa, sizeof(sa));
}

/* A client can browse over its link-local IPv6 address. Only routed
 * neighbour addresses may be published, even for a link-local response. */
static bool sender(const struct endpoint *e, const uint8_t *mac, const unsigned char *ip, int family)
{
	if (memcmp(mac, e->mac, 6))
		return false;
	if (family == V4) {
		for (unsigned i = 0; i < e->n4; i++)
			if (!memcmp(ip, &e->v4[i], 4))
				return true;
	} else {
		if (ip[0] == 0xfe && (ip[1] & 0xc0) == 0x80)
			return true;
		for (unsigned i = 0; i < e->n6; i++)
			if (!memcmp(ip, &e->v6[i], 16))
				return true;
	}
	return false;
}

static void message(const struct policy *live, struct link links[N_SIDES][FAMILIES],
		   struct browse window[MAX_PAIRS][FAMILIES], int side, int family,
		    const uint8_t *mac, const unsigned char *source, const unsigned char *dns, size_t n)
{
	unsigned char reply[MAX_DNS];
	int64_t now = monotime();
	for (unsigned i = 0; i < live->count; i++) {
		const struct grant *g = &live->pair[i];
		const struct endpoint *client = &g->side[MAIN], *device = &g->side[IOT];
		if (!sender(&g->side[side], mac, source, family))
			continue;
		const struct in_addr *ip4 = client->n4 && device->n4 ? &device->v4[0] : NULL;
		const struct in6_addr *ip6 = client->n6 && device->n6 ? &device->v6[0] : NULL;
		if (!ip4 && !ip6)
			continue;

		/* Keep independent windows for simultaneous AirPlay, RAOP and
		 * HomeKit queries. One reply must not consume another service. */
		if (side == MAIN) {
			struct browse *b = &window[i][family];
			int requested = bonjour_question(dns, n), mask = 0;
			for (int k = 0; k < SERVICES; k++) {
				if (!(requested & (1 << k)) || now < b->next[k])
					continue;
				b->until[k] = now + WINDOW_MS;
				b->next[k] = now + 500;
				mask |= 1 << k;
			}
			if (mask) {
				int target = ip6 && (family == V6 || !ip4) ? V6 : V4;
				size_t size = bonjour_browse(reply, sizeof(reply), mask);
				deliver(&links[IOT][target], device->mac, reply, size);
			}
		} else {
			for (int k = 0; k < SERVICES; k++) {
				if (now >= window[i][V4].until[k] && now >= window[i][V6].until[k])
					continue;
				size_t size = bonjour_answer(dns, n, reply, sizeof(reply), 1 << k, ip4, ip6);
				if (!size)
					continue;
				for (int f = 0; f < FAMILIES; f++) {
					if (now >= window[i][f].until[k])
						continue;
					deliver(&links[MAIN][f], client->mac, reply, size);
					window[i][f].until[k] = 0;
				}
			}
		}
	}
}

/* The mesh tunnel can deliver several verified datagrams in one UDP GRO
 * buffer. Only the kernel can supply these boundaries. Do not infer them
 * from DNS contents or skip checksum validation on an ordinary packet. */
static size_t datagram_size(const struct virtio_net_hdr *h, int family,
			    const unsigned char *ip, size_t hlen, size_t n)
{
	const unsigned char *udp = ip + hlen;
	size_t size = h->gso_size;
	if (n < 20)
		return 0;
	if (h->gso_type == VIRTIO_NET_HDR_GSO_NONE) {
		if (size || n-8 > MAX_RX || (word(udp+6) && udp_sum(family, ip, udp, n)))
			return 0;
		return n-8;
	}
	if (h->gso_type != VIRTIO_NET_HDR_GSO_UDP_L4 || size < 12 ||
	    size > MAX_RX || size >= n-8 || n-8 > 64*size ||
	    ((n-8)%size && (n-8)%size < 12))
		return 0;
	if (h->flags == VIRTIO_NET_HDR_F_DATA_VALID)
		return size;
	uint16_t seed = finish(pseudo(family, ip, n)) ^ 0xffff;
	if (h->flags != VIRTIO_NET_HDR_F_NEEDS_CSUM ||
	    h->csum_start != ETH_HLEN + hlen || h->csum_offset != 6 ||
	    word(udp+6) != seed)
		return 0;
	return size;
}

static void handle(const struct policy *live, struct link links[N_SIDES][FAMILIES],
		   struct browse window[MAX_PAIRS][FAMILIES], int side, int family)
{
	struct link *in = &links[side][family];
	struct sockaddr_ll from = {};
	socklen_t len = sizeof(from);
	static struct {
		struct virtio_net_hdr hdr;
		unsigned char ethernet[ETH_HLEN];
		unsigned char payload[65535];
	} packet;
	unsigned char *frame = packet.payload;
	ssize_t received = recvfrom(in->fd, &packet, sizeof(packet), MSG_TRUNC,
				    (struct sockaddr *)&from, &len);
	const size_t prefix = sizeof(packet.hdr) + ETH_HLEN;
	if (received < (ssize_t)prefix || received > (ssize_t)sizeof(packet))
		return;
	received -= prefix;
	bool v6 = family == V6;
	unsigned hlen = v6 ? 40 : 20;
	if (received < hlen+20 || from.sll_halen != 6 ||
	    word(packet.ethernet + 12) != (v6 ? ETH_P_IPV6 : ETH_P_IP) ||
	    memcmp(packet.ethernet+6, from.sll_addr, 6) ||
	    (unsigned)from.sll_ifindex != in->index || from.sll_pkttype == PACKET_OUTGOING)
		return;
	unsigned char *udp = frame+hlen, *dns = udp+8;
	unsigned n = word(udp+4);
	if (n < 20 || hlen+n > (unsigned)received ||
	    word(udp) != 5353 || word(udp+2) != 5353)
		return;
	if (v6) {
		if (frame[0] >> 4 != 6 || frame[6] != IPPROTO_UDP || frame[7] != 255 ||
		    word(frame+4) != n || memcmp(frame+24, in->group, 16) || !word(udp+6))
			return;
	} else {
		if (frame[0] != 0x45 || frame[8] != 255 || frame[9] != IPPROTO_UDP ||
		    (word(frame+6) & 0x3fff) || word(frame+2) != n+20 ||
		    memcmp(frame+16, in->group, 4) || finish(sum(0, frame, 20)))
			return;
	}
	size_t step = datagram_size(&packet.hdr, family, frame, hlen, n);
	if (!step)
		return;
	for (size_t offset = 0; offset < n-8; offset += step) {
		size_t left = n-8-offset;
		message(live, links, window, side, family, from.sll_addr, frame+(v6 ? 8 : 12),
			dns+offset, left < step ? left : step);
	}
}

void discovery(int fd, unsigned main_index, unsigned iot_index)
{
	struct link links[N_SIDES][FAMILIES] = {};
	struct browse windows[MAX_PAIRS][FAMILIES] = {};
	struct policy config = {};
	struct pollfd fds[1+N_SIDES*FAMILIES];
	int64_t expiry = monotime() + LEASE_MS;

	fds[0] = (struct pollfd){ fd, POLLIN, 0 };
	for (int side = 0; side < N_SIDES; side++)
		for (int f = 0; f < FAMILIES; f++) {
			struct link *l = &links[side][f];
			if (!configure(l, side == MAIN ? main_index : iot_index, f))
				_exit(1);
			fds[1+side*FAMILIES+f] = (struct pollfd){ l->fd, POLLIN, 0 };
		}

	/* Drop administrator privileges before parsing any DNS input. */
	if (setgroups(0, NULL) || setgid(65534) || setuid(65534) ||
	    prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) || prctl(PR_SET_PDEATHSIG, SIGTERM))
		_exit(1);
	while (monotime() < expiry) {
		int ret = poll(fds, sizeof(fds)/sizeof(*fds), 1000);
		if (ret < 0 && errno == EINTR)
			continue;
		if (ret < 0 || (fds[0].revents & (POLLHUP|POLLERR|POLLNVAL)))
			break;
		if (fds[0].revents & POLLIN) {
			struct policy p;
			if (recv(fd, &p, sizeof(p), 0) != sizeof(p) || p.count > MAX_PAIRS)
				break;
			if (memcmp(&p, &config, sizeof(p)))
				memset(windows, 0, sizeof(windows));
			config = p;
			addresses(links);
			expiry = monotime()+LEASE_MS;
		}
		if (monotime() >= expiry)
			break;
		for (int side = 0; side < N_SIDES; side++)
			for (int f = 0; f < FAMILIES; f++) {
				short events = fds[1+side*FAMILIES+f].revents;
				if (events & (POLLHUP|POLLERR|POLLNVAL))
					_exit(1);
				if (events & POLLIN)
					handle(&config, links, windows, side, f);
			}
	}
	_exit(0);
}
