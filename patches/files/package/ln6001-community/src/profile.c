// SPDX-License-Identifier: GPL-2.0-only
// Single peer on the private control network. No shell, filenames or RPC over the wire.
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
#include <unistd.h>

#define STATE "/var/run/ln6001-mesh/"
#define LIMIT 1024
static unsigned char secret[48];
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
	int fd = open(STATE "peer", O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600);
	if (fd < 0)
		return errno == EEXIST && load(STATE "peer", current) == 44 && !memcmp(key, current, 44);
	int ok = write(fd, key, 44) == 44;
	close(fd);
	if (!ok) unlink(STATE "peer");
	return ok;
}

// A successful download isn't evidence that the radios applied the profile.
// Retain an atomic reference to precisely the acknowledged, immutable snapshot.
static int publish(SSL *tls)
{
	unsigned char frame[2+LIMIT], reply;
	char name[128];
	snprintf(name, sizeof(name), STATE "sent-%ld", (long)getpid());
	if (link(STATE "profile", name)) return 0;
	int n = load(name, frame+2);
	frame[0] = n >> 8;
	frame[1] = n;
	if (n && SSL_write(tls, frame, n+2) == n+2 && receive(tls, &reply, 1)) {
		if (reply == 'A' && accept_peer(tls) && !rename(name, STATE "confirmed")) {
			unlink(name); /* Same-inode renames may leave the old link. */
			return SSL_write(tls, "Y", 1) == 1;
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
	if (!confirm)
		return SSL_write(tls, "G", 1) == 1 && fwrite(data, 1, n, stdout) == (size_t)n && !fflush(stdout);
	if (load(STATE "current", local) != n || memcmp(data, local, n)) return 0;
	if (load(STATE "public", local) != 44) return 0;
	return SSL_write(tls, "A", 1) == 1 && SSL_write(tls, local, 44) == 44 &&
	       receive(tls, data, 1) && data[0] == 'Y';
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
	int wired = argc == 3 && !strcmp(argv[2],"wired");
	if (!wired && argc != 2) return 2;
	const char *dev = wired ? "lnwg" : "br-mesh";
	const char *local = wired ? "169.254.240.9" : "192.0.2.1";
	const char *remote = wired ? "169.254.240.10" : "192.0.2.2";
	int serving = !strcmp(argv[1],"serve"), confirm = !strcmp(argv[1],"confirm");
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
		alarm(7);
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
			alarm(5);
			_exit(transfer(ctx,fd,1,0));
		}
		close(fd);
		sleep(1);
	}
}
