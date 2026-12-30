// SPDX-License-Identifier: GPL-2.0-only
/* Button-scoped BLE rendezvous. Initial pairing retains the v1 exchange.
 * An additional satellite also needs the existing backhaul credentials.
 * This is proximity onboarding, not manufacturer attestation. */
#define _GNU_SOURCE
#include <bluetooth/bluetooth.h>
#include <bluetooth/hci.h>
#include <bluetooth/l2cap.h>
#include <errno.h>
#include <openssl/evp.h>
#include <openssl/hmac.h>
#include <openssl/kdf.h>
#include <openssl/sha.h>
#include <openssl/rand.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

/* Linux Bluetooth management socket ABI, controller hci0. */
enum { DISCOVER = 0x23, STOP = 0x24, FEATURES = 0x3d, ADD = 0x3e, REMOVE = 0x3f,
       FOUND = 0x12, PSM = 0x0087, TIMEOUT = 2, OVERLAP = 3, FAILED = 4 };
static const unsigned char service[16] = {
    0xe6,0x41,0xd4,0xec,0x6d,0x92,0xee,0xad,0x54,0x44,0x6a,0x01,0xdd,0x82,0x16,0x27
};
typedef unsigned char byte;
static int mg = -1;
static bool scanning, advertising;
static byte instance = 1, le = 6;
static volatile sig_atomic_t stopped;
static struct sockaddr_l2 local = {
    .l2_family = AF_BLUETOOTH, .l2_bdaddr_type = BDADDR_LE_PUBLIC
};
static void stop(int sig) { stopped = sig; }
static int64_t now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}
static int ready(int fd, short events, int64_t until)
{
    struct pollfd p = { .fd = fd, .events = events };
    int ms = until - now();
    if (stopped || ms <= 0 || poll(&p, 1, ms) <= 0) return 0;
    return !!(p.revents & events);
}
static unsigned get16(const byte *p) { return p[0] | (unsigned)p[1] << 8; }
static int event(byte *buf, int64_t until)
{
    while (ready(mg, POLLIN, until)) {
        ssize_t n = recv(mg, buf, 1024, 0);
        if (n < 6) break;
        if (get16(buf+2) == 0 && get16(buf+4) == n-6) return get16(buf);
    }
    return -1;
}
static bool command(byte op, const void *data, unsigned len)
{
    byte buf[1024] = { op,0,0,0,len,0 };
    if (len) memcpy(buf+6, data, len);
    if (send(mg, buf, len+6, 0) != len+6) return false;
    int64_t until = now()+3500;
    for (;;) {
        int e = event(buf, until);
        if (e < 0) return false;
        if ((e != 1 && e != 2) || get16(buf+4) < 3 || get16(buf+6) != op) continue;
        if (buf[8]) return false;
        if (op != FEATURES) return true;
        /* Do not displace another advertiser. */
        return get16(buf+4) >= 11 && buf[15] && !buf[16];
    }
}
static bool quiet(void)
{
    bool ok = true;
    if (scanning && command(STOP, &le, 1)) scanning = false;
    if (advertising && command(REMOVE, &instance, 1)) advertising = false;
    if (scanning || advertising) ok = false;
    return ok;
}
static void cleanup(void)
{
    if (mg < 0) return;
    stopped = 0;
    quiet();
    close(mg);
}
/* Service Data - 128 bit UUID. One version/role byte, 96 bit commitment. */
static void tag(const byte key[32], byte out[12])
{
    byte md[32];
    SHA256(key, 32, md);
    memcpy(out, md, 12);
}
static bool advertise(byte role, const byte key[32])
{
    byte cmd[42] = { 1,1,0,0,0,0,0,125,0,31,0,30,0x21 };
    memcpy(cmd+13,service,16);
    cmd[29]=role;
    tag(key, cmd+30);
    advertising = command(ADD, cmd, sizeof(cmd));
    return advertising;
}
struct peer {
    struct sockaddr_l2 addr;
    byte digest[12];
    bool seen;
    byte role;
};
static int found(struct peer *p, const byte *v, unsigned n, byte role)
{
    if (n < 14 || get16(v+12) != n-14 || (v[6]!=1 && v[6]!=2)) return 0;
    int rssi = (int8_t)v[7];
    if (rssi < -45 || rssi > 0) return 0;
    for (unsigned i=14; i<n && v[i]; i+=v[i]+1) {
        if (i+v[i]>=n) return 0;
        if (v[i]!=30 || v[i+1]!=0x21 || memcmp(v+i+2,service,16))
            continue;
        byte offered = v[i+18];
        if (offered != role && !(role == 0x11 && offered == 0x21)) continue;
        if (p->seen && (p->role != offered || memcmp(&p->addr.l2_bdaddr,v,6) ||
                         memcmp(p->digest,v+i+19,12))) return OVERLAP;
        p->seen = true;
        p->role = offered;
        p->addr = local;
        p->addr.l2_bdaddr_type = v[6];
        p->addr.l2_psm = htobs(PSM);
        memcpy(&p->addr.l2_bdaddr,v,6);
        memcpy(p->digest,v+i+19,12);
    }
    return 0;
}
static int discover(struct peer *p, byte role, int seconds)
{
    if (!command(DISCOVER,&le,1)) return FAILED;
    scanning = true;
    int64_t until = now()+seconds*1000;
    byte buf[1024];
    int result = 0;
    while (!stopped) {
        int e = event(buf,until);
        if (e < 0) break;
        if (e == FOUND && (result=found(p,buf+6,get16(buf+4),role))) break;
    }
    if (!quiet() || stopped || now()+100 < until) return result ? result : FAILED;
    return result;
}
static int dial(struct peer *p)
{
    int fd = socket(AF_BLUETOOTH,SOCK_SEQPACKET|SOCK_NONBLOCK,BTPROTO_L2CAP);
    if (fd < 0 || bind(fd,(void *)&local,sizeof(local))) return -1;
    if (connect(fd,(void *)&p->addr,sizeof(p->addr)) && errno!=EINPROGRESS) return -1;
    int err=0;
    socklen_t len=sizeof(err);
    if (!ready(fd,POLLOUT,now()+10000) ||
        getsockopt(fd,SOL_SOCKET,SO_ERROR,&err,&len) || err) return -1;
    return fd;
}
static int listen_le(void)
{
    struct sockaddr_l2 addr=local;
    addr.l2_psm=htobs(PSM);
    int fd=socket(AF_BLUETOOTH,SOCK_SEQPACKET|SOCK_NONBLOCK,BTPROTO_L2CAP);
    if (fd<0 || bind(fd,(void *)&addr,sizeof(addr)) || listen(fd,2)) return -1;
    return fd;
}
static bool key_material(EVP_PKEY *key, const byte remote[32], const byte keys[64],
                         bool extra, byte result[96])
{
    byte shared[32];
    size_t len=sizeof(shared);
    EVP_PKEY *peer=EVP_PKEY_new_raw_public_key(EVP_PKEY_X25519,NULL,remote,32);
    EVP_PKEY_CTX *ctx=EVP_PKEY_CTX_new(key,NULL);
    EVP_PKEY_CTX *hk=EVP_PKEY_CTX_new_id(EVP_PKEY_HKDF,NULL);
    byte label[]="LN6001 BLE mesh v1";
    if (extra) label[sizeof(label)-2]='2';
    bool ok = peer && ctx && hk && EVP_PKEY_derive_init(ctx)>0 &&
        EVP_PKEY_derive_set_peer(ctx,peer)>0 &&
        EVP_PKEY_derive(ctx,shared,&len)>0 && len==32 &&
        EVP_PKEY_derive_init(hk)>0 && EVP_PKEY_CTX_set_hkdf_md(hk,EVP_sha256())>0 &&
        EVP_PKEY_CTX_set1_hkdf_salt(hk,label,sizeof(label)-1)>0 &&
        EVP_PKEY_CTX_set1_hkdf_key(hk,shared,32)>0 &&
        EVP_PKEY_CTX_add1_hkdf_info(hk,keys,64)>0 &&
        EVP_PKEY_derive(hk,result,&(size_t){extra ? 96 : 64})>0;
    OPENSSL_cleanse(shared,sizeof(shared));
    EVP_PKEY_free(peer);
    EVP_PKEY_CTX_free(ctx);
    EVP_PKEY_CTX_free(hk);
    return ok;
}
/* Additional peer: slot, SSID suffix, SAE password and controller MLD.
 * The original pair's profile key and network credentials are never the
 * same key. Keep the record local until its authentication tag verifies.
 * Use small records to stay within the original LE packet size. */
enum { JOIN = 1+12+48+17, IV = 12, TAG = 16 };
static bool protect(bool seal, const byte key[32], byte data[JOIN], byte packet[IV+JOIN+TAG])
{
    EVP_CIPHER_CTX *ctx=EVP_CIPHER_CTX_new();
    if (!ctx) return false;
    byte buf[JOIN+EVP_MAX_BLOCK_LENGTH], *tag=packet+IV+JOIN;
    int n=0, tail=0;
    bool ok=(!seal || RAND_bytes(packet,IV)==1) &&
        EVP_CipherInit_ex(ctx,EVP_aes_256_gcm(),NULL,key,packet,seal)==1 &&
        EVP_CipherUpdate(ctx,buf,&n,seal ? data : packet+IV,JOIN)==1 &&
        (seal || EVP_CIPHER_CTX_ctrl(ctx,EVP_CTRL_GCM_SET_TAG,TAG,tag)==1) &&
        EVP_CipherFinal_ex(ctx,buf+n,&tail)==1 && n+tail==JOIN &&
        (!seal || EVP_CIPHER_CTX_ctrl(ctx,EVP_CTRL_GCM_GET_TAG,TAG,tag)==1);
    if (ok) memcpy(seal ? packet+IV : data,buf,JOIN);
    EVP_CIPHER_CTX_free(ctx);
    OPENSSL_cleanse(buf,sizeof(buf));
    return ok;
}
static bool invitation(int fd, bool client, const byte key[32], byte data[JOIN+1])
{
    byte packet[IV+JOIN+TAG];
    if (!client && (fread(data,1,JOIN,stdin)!=JOIN || getchar()!=EOF ||
                    !protect(true,key,data,packet))) return false;
    int64_t until=now()+6000;
    for (size_t i=0; i<sizeof(packet); i+=32) {
        ssize_t n=sizeof(packet)-i<32 ? sizeof(packet)-i : 32;
        if (!ready(fd,client ? POLLIN : POLLOUT,until)) return false;
        if (client) {
            if (recv(fd,packet+i,n,MSG_TRUNC)!=n) return false;
        } else if (send(fd,packet+i,n,MSG_NOSIGNAL)!=n) return false;
    }
    return !client || protect(false,key,data,packet);
}
static int enroll(bool client, bool probe, bool extra)
{
    byte keys[64], output[96], hash[12], join[JOIN+1]={0};
    struct peer p={0};
    int rc;
    if (client) {
        rc=discover(&p,0x11,6);
        if (rc) return rc;
        if (!p.seen) return TIMEOUT;
        if (probe) return 0;
        extra = p.role == 0x21;
    }
    byte *mine=keys+(client?32:0), *other=keys+(client?0:32);
    EVP_PKEY *key=EVP_PKEY_Q_keygen(NULL,NULL,"X25519");
    size_t len=32;
    if (!key || !EVP_PKEY_get_raw_public_key(key,mine,&len) || len!=32) return FAILED;
    int fd;
    if (client) {
        fprintf(stderr,"BLE: controller found\n");
        fd=dial(&p);
        if (fd<0 || !ready(fd,POLLIN,now()+6000) ||
            recv(fd,other,32,MSG_TRUNC)!=32) return FAILED;
        tag(other,hash);
        if (memcmp(p.digest,hash,12) || !advertise(extra?0x22:0x12,mine) ||
            send(fd,mine,32,MSG_NOSIGNAL)!=32) return FAILED;
    } else {
        int listener=listen_le();
        if (listener<0 || !advertise(extra?0x21:0x11,mine)) return FAILED;
        fprintf(stderr,"BLE: waiting for satellite\n");
        if (!ready(listener,POLLIN,now()+120000)) return TIMEOUT;
        fd=accept4(listener,NULL,NULL,SOCK_NONBLOCK);
        if (fd<0 || !quiet() || send(fd,mine,32,MSG_NOSIGNAL)!=32 ||
            !ready(fd,POLLIN,now()+8000) || recv(fd,other,32,MSG_TRUNC)!=32) return FAILED;
        fprintf(stderr,"BLE: checking satellite\n");
        if ((rc=discover(&p,extra?0x22:0x12,6))) return rc;
        tag(other,hash);
        if (!p.seen || memcmp(hash,p.digest,12) || ready(listener,POLLIN,now()+50))
            return OVERLAP;
        close(listener);
    }
    if (!memcmp(mine,other,32) || !key_material(key,other,keys,extra,output)) return FAILED;
    EVP_PKEY_free(key);
    /* Both ends confirm the fresh session before altering Wi-Fi. */
    byte confirm[32], expected[32], response[32];
    const byte *tx=client?keys+32:keys, *rx=client?keys:keys+32;
    if (!HMAC(EVP_sha256(),output+32,32,tx,32,confirm,NULL) ||
        !HMAC(EVP_sha256(),output+32,32,rx,32,expected,NULL) ||
        send(fd,confirm,32,MSG_NOSIGNAL)!=32 ||
        !ready(fd,POLLIN,now()+14000) || recv(fd,response,32,MSG_TRUNC)!=32 ||
        CRYPTO_memcmp(expected,response,32) || !quiet()) return FAILED;
    /* Do not close a sequenced-packet Bluetooth channel with the last
     * confirmation still waiting in the controller's transmit queue. */
    if (extra && !invitation(fd,client,output+64,join)) return FAILED;
    byte ok=1;
    if (client) {
        if (send(fd,&ok,1,MSG_NOSIGNAL)!=1) return FAILED;
        ready(fd,POLLIN,now()+1200);
    } else if (!ready(fd,POLLIN,now()+3000) || recv(fd,&ok,1,MSG_TRUNC)!=1 || ok!=1)
        return FAILED;
    close(fd);
    /* Private pipe only. Preserve the existing profile input format. */
    printf("%s ",client?"satellite":"controller");
    for (int i=0;i<30;i++) printf("%02x",output[i]);
    if (extra && client) printf(" %s",join);
    putchar('\n');
    OPENSSL_cleanse(join,sizeof(join));
    OPENSSL_cleanse(output,sizeof(output));
    return fflush(stdout) ? FAILED : 0;
}
int main(int argc,char **argv)
{
    if (argc!=2 || (strcmp(argv[1],"controller") && strcmp(argv[1],"satellite") &&
                    strcmp(argv[1],"add") && strcmp(argv[1],"probe"))) return FAILED;
    if (prctl(PR_SET_PDEATHSIG,SIGTERM) || getppid()==1) return FAILED;
    signal(SIGTERM,stop);
    signal(SIGINT,stop);
    signal(SIGPIPE,SIG_IGN);
    struct sockaddr_hci control={
        .hci_family=AF_BLUETOOTH,.hci_dev=HCI_DEV_NONE,.hci_channel=HCI_CHANNEL_CONTROL
    };
    mg=socket(AF_BLUETOOTH,SOCK_RAW|SOCK_CLOEXEC,BTPROTO_HCI);
    if (mg<0 || bind(mg,(void *)&control,sizeof(control))) return FAILED;
    atexit(cleanup);
    if (!command(FEATURES,NULL,0)) return FAILED;
    bool extra=!strcmp(argv[1],"add");
    int rc=enroll(!extra && strcmp(argv[1],"controller")!=0,!strcmp(argv[1],"probe"),extra);
    if (rc==FAILED) perror("BLE enrollment");
    return rc;
}
