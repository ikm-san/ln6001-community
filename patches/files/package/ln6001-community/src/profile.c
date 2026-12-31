// SPDX-License-Identifier: GPL-2.0-only
// One pinned peer per control socket. No shell, filenames or RPC over the wire.
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <net/if.h>
#include <openssl/ssl.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define STATE "/var/run/ln6001-mesh/"
#define LIMIT 1024
static unsigned char secret[48];
static int additional;
static const char identity[] = "LN6001-profile-v3";

static unsigned int client(SSL *ssl, const char *hint, char *id, unsigned int n,
                           unsigned char *psk, unsigned int cap)
{
	if (n < sizeof(identity) || cap < sizeof(secret)) return 0;
	memcpy(id, identity, sizeof(identity));
	memcpy(psk, secret, sizeof(secret));
	return sizeof(secret);
}

static unsigned int server(SSL *ssl, const char *id, unsigned char *psk, unsigned int cap)
{
	if (!id || strcmp(id, identity) || cap < sizeof(secret)) return 0;
	memcpy(psk, secret, sizeof(secret));
	return sizeof(secret);
}

static int receive(SSL *tls, unsigned char *p, int n)
{
	while (n > 0) {
		int got = SSL_read(tls, p, n);
		if (got <= 0) return 0;
		p += got;
		n -= got;
	}
	return 1;
}

static int load(const char *path, unsigned char *data)
{
	FILE *src = fopen(path, "r");
	if (!src) return 0;
	int n = fread(data, 1, LIMIT, src);
	int valid = feof(src) && !ferror(src) && n && n < LIMIT;
	fclose(src);
	return valid ? n : 0;
}

// Exchange only WireGuard public keys inside the authenticated session.
// A paired unit never accepts a different peer key on a later sync.
static int accept_peer(SSL *tls)
{
	unsigned char key[45]={0}, current[LIMIT];
	if (!receive(tls, key, 44) || key[43] != '=' ||
	    strspn((char *)key, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+/") != 43)
		return 0;
	int fd = open("peer", O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600);
	if (fd < 0)
		return errno == EEXIST && load("peer", current) == 44 && !memcmp(key, current, 44);
	int ok = write(fd, key, 44) == 44;
	close(fd);
	if (!ok) unlink("peer");
	return ok;
}

// One radio report per client band. Requests and replies use the same PSK
// session as the profile. Only already enrolled peers can exchange reports.
// Store an immutable snapshot, never an arbitrary path supplied by the peer.
static int report(SSL *tls, int serving)
{
	unsigned char data[2+LIMIT];
	const char *src = serving ? "reports" : "local.nr";
	int n = load(src, data+2);
	if (!n || (!serving && n > 306)) return 0;
	data[0] = n >> 8;
	data[1] = n;
	if (SSL_write(tls, data, n+2) != n+2 || !receive(tls, data, 2)) return 0;
	n = (data[0] << 8) | data[1];
	if (!n || n > (serving ? 306 : 918) || !receive(tls, data, n)) return 0;
	for (int i=0; i<n; i++)
		if (!data[i] || !strchr("0123456789abcdef -\n", data[i])) return 0;
	if (!serving) return fwrite(data,1,n,stdout)==(size_t)n && !fflush(stdout);
	char name[48];
	snprintf(name, sizeof(name), "sent-nr-%ld", (long)getpid());
	int fd=open(name,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW,0600);
	if (fd<0) return 0;
	int ok=write(fd,data,n)==n;
	close(fd);
	if (ok && !rename(name,"peer.nr")) return 1;
	unlink(name);
	return 0;
}

// The optional second byte travels in the same TLS record as the
// acknowledgement. Older satellites read only 'Y'. Use boot time so
// the first network time sync cannot invalidate a fresh measurement.
static int acknowledge(SSL *tls)
{
	unsigned char ack[2] = { 'Y', 0 };
	struct timespec now;
	unsigned long stamp;
	unsigned int mask;
	int n = 1;
	FILE *fp = fopen("/var/run/ln6001-internet", "r");
	if (fp) {
		if (fscanf(fp, "%lu %u", &stamp, &mask) == 2 && mask <= 3 &&
		    !clock_gettime(CLOCK_BOOTTIME, &now) &&
		    stamp <= now.tv_sec && now.tv_sec - stamp < 160)
			ack[n++] = '0' + mask;
		fclose(fp);
	}
	return SSL_write(tls, ack, n) == n;
}

// A successful download isn't evidence that the radios applied the profile.
// Retain an atomic reference to precisely the acknowledged, immutable snapshot.
static int publish(SSL *tls)
{
	unsigned char frame[2+LIMIT], reply;
	char name[128];
	snprintf(name, sizeof(name), "sent-%ld", (long)getpid());
	if (link("profile", name)) return 0;
	int n = load(name, frame+2);
	frame[0] = n >> 8;
	frame[1] = n;
	if (n && SSL_write(tls, frame, n+2) == n+2 && receive(tls, &reply, 1)) {
		/* Optional, separate from the original enrollment frame. */
		int zones = reply == 'T' || reply == 'S';
		const char *path = zones ? "zones" : "visitor";
		if ((reply == 'W' || reply == 'T') && !access("confirmed",F_OK) && !access("peer",F_OK)) {
			unsigned char applied[LIMIT];
			unlink(name);
			if (link(path,name)) return 0;
			n = load(name, frame+2);
			int ok = n && receive(tls,applied,n) && !memcmp(applied,frame+2,n)
				&& !rename(name, zones ? "zones.ok" : "visitor.ok");
			unlink(name);
			return ok && SSL_write(tls,"Y",1)==1;
		}
		if ((reply == 'V' || reply == 'S') && !access("confirmed",F_OK) && !access("peer",F_OK)) {
			unlink(name);
			n = load(path, frame+2);
			if (!n) return 0;
			frame[0] = n >> 8;
			frame[1] = n;
			return SSL_write(tls, frame, n+2) == n+2;
		}
		if (reply == 'N' && !access("confirmed",F_OK) && !access("peer",F_OK)) {
			unlink(name);
			return report(tls,1);
		}
		if (reply == 'A' && accept_peer(tls) && !rename(name, "confirmed")) {
			unlink(name); /* Same-inode renames may leave the old link. */
			// Let the controller cancel or persist a pending addition before
			// its satellite commits. A cancelled session never sees success.
			if (additional) {
				int attempts=60;
				while (access("registered", F_OK)) {
					if (!attempts-- || access("confirmed", F_OK)) return 0;
					usleep(100000);
				}
			}
			return acknowledge(tls);
		}
	}
	unlink(name);
	return 0;
}

static int download(SSL *tls, int confirm)
{
	unsigned char data[LIMIT], local[LIMIT];
	if (!receive(tls, data, 2)) return 0;
	int n = (data[0] << 8) | data[1];
	if (!n || n >= LIMIT || !receive(tls, data, n)) return 0;
	if (confirm==4 || confirm==6) {
		n = load(confirm==6 ? "zones" : "visitor",local);
		return n && SSL_write(tls,confirm==6 ? "T" : "W",1)==1 && SSL_write(tls,local,n)==n &&
			receive(tls,data,1) && data[0]=='Y';
	}
	if (confirm==3 || confirm==5) {
		if (SSL_write(tls,confirm==5 ? "S" : "V",1)!=1 || !receive(tls, data, 2)) return 0;
		n = (data[0] << 8) | data[1];
		return n>0 && n<LIMIT && receive(tls,data,n) &&
			fwrite(data,1,n,stdout)==(size_t)n && !fflush(stdout);
	}
	if (confirm==2) return SSL_write(tls,"N",1)==1 && report(tls,0);
	if (!confirm)
		return SSL_write(tls, "G", 1) == 1 && fwrite(data, 1, n, stdout) == (size_t)n && !fflush(stdout);
	if (load("current", local) != n || memcmp(data, local, n)) return 0;
	if (load("public", local) != 44) return 0;
	if (SSL_write(tls, "A", 1) != 1 || SSL_write(tls, local, 44) != 44)
		return 0;
	int got = SSL_read(tls, data, 2);
	if (got < 1 || data[0] != 'Y') return 0;
	if (got == 2 && data[1] >= '0' && data[1] <= '3')
		putchar(data[1]);
	return 1;
}

static int transfer(SSL_CTX *ctx, int fd, int serving, int confirm)
{
	SSL *tls = SSL_new(ctx);
	int ok = 0;
	if (!tls || !SSL_set_fd(tls, fd)) goto done;
	if ((serving ? SSL_accept(tls) : SSL_connect(tls)) != 1 || !SSL_session_reused(tls)) goto done;
	ok = serving ? publish(tls) : download(tls, confirm);
	SSL_shutdown(tls);
done:
	SSL_free(tls);
	return !ok;
}

int main(int argc, char **argv)
{
	if (argc != 2 && argc != 3) return 2;
	int serving = !strcmp(argv[1],"serve"), confirm = !strcmp(argv[1],"confirm");
	if (!strcmp(argv[1],"zones-ok")) confirm=6;
	if (!strcmp(argv[1],"zones")) confirm=5;
	if (!strcmp(argv[1],"visitor-ok")) confirm=4;
	if (!strcmp(argv[1],"visitor")) confirm=3;
	if (!strcmp(argv[1],"neighbors")) confirm=2;
	int wired = argc == 3 && !strcmp(argv[2],"wired");
	int radio = argc == 3 && (serving ?
		(!strcmp(argv[2],"node2") || !strcmp(argv[2],"node3")) : !strcmp(argv[2],"radio"));
	if (argc == 3 && !wired && !radio) return 2;
	additional = radio;
	if (chdir(STATE) || (serving && radio && chdir(argv[2]))) return 2;
	const char *dev = radio ? "lnframe" : wired ? "lnwg" : "br-mesh";
	const char *local = radio ? "169.254.240.13" : wired ? "169.254.240.9" : "192.0.2.1";
	const char *remote = radio ? "169.254.240.14" : wired ? "169.254.240.10" : "192.0.2.2";
	if (!serving && !confirm && strcmp(argv[1],"fetch")) return 2;
	if (serving && (prctl(PR_SET_PDEATHSIG, SIGTERM) || getppid() == 1)) return 2;
	if (fread(secret, 1, sizeof(secret), stdin) != sizeof(secret) || getchar() != EOF)
		return 2;
	signal(SIGPIPE, SIG_IGN);
	umask(077);
	SSL_CTX *ctx = SSL_CTX_new(TLS_method());
	if (!ctx || !SSL_CTX_set_min_proto_version(ctx,TLS1_3_VERSION) ||
	    !SSL_CTX_set_ciphersuites(ctx,"TLS_AES_128_GCM_SHA256") ||
	    !SSL_CTX_set_num_tickets(ctx,0)) return 2;
	if (!serving) SSL_CTX_set_verify(ctx,SSL_VERIFY_PEER,NULL);
	SSL_CTX_set_psk_client_callback(ctx,client);
	SSL_CTX_set_psk_server_callback(ctx,server);
	struct sockaddr_in addr = { .sin_family = AF_INET, .sin_port = htons(49761) };
	if (inet_pton(AF_INET,local,&addr.sin_addr) != 1) return 2;
	int sock = socket(AF_INET, SOCK_STREAM, 0), yes = 1;
	if (sock < 0 || setsockopt(sock,SOL_SOCKET,SO_BINDTODEVICE,dev,strlen(dev)+1)) return 2;
	if (!serving) {
		alarm(additional ? 10 : 7);
		if (connect(sock,(struct sockaddr *)&addr,sizeof(addr))) return 1;
		return transfer(ctx,sock,0,confirm);
	}
	signal(SIGCHLD,SIG_IGN);
	if (setsockopt(sock,SOL_SOCKET,SO_REUSEADDR,&yes,sizeof(yes)) ||
	    bind(sock,(struct sockaddr *)&addr,sizeof(addr)) || listen(sock,2)) return 2;
	for (;;) {
		struct sockaddr_in peer;
		socklen_t len = sizeof(peer);
		int fd = accept(sock,(struct sockaddr *)&peer,&len);
		if (fd < 0) return 1;
		// Only the paired network peer may attempt the bounded handshake.
		if (peer.sin_addr.s_addr == inet_addr(remote) && fork() == 0) {
			close(sock);
			alarm(additional ? 8 : 5);
			_exit(transfer(ctx,fd,1,0));
		}
		close(fd);
		sleep(1);
	}
}
