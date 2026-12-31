/* SPDX-License-Identifier: GPL-2.0-only */
/* Run on a Linux build host. No network, root access or firewall changes. */
#define main trust_service_main
#include "../package/luci-app-ln6001-segments/src/trust.c"
#undef main
#include "../package/luci-app-ln6001-segments/src/discovery.c"
#include <assert.h>

static void segments(int family)
{
	unsigned char frame[128] = {0};
	unsigned hlen = family == V4 ? 20 : 40, n = 8+2*32;
	unsigned char *udp = frame+hlen;
	struct virtio_net_hdr hdr = {0};

	put16(udp, 5353);
	put16(udp+2, 5353);
	put16(udp+4, n);
	put16(udp+6, udp_sum(family, frame, udp, n));
	assert(datagram_size(&hdr, family, frame, hlen, n) == 64);
	udp[20] ^= 1;
	assert(!datagram_size(&hdr, family, frame, hlen, n));

	/* A checksum seed from a coalesced packet is not a normal UDP checksum. */
	put16(udp+6, finish(pseudo(family, frame, n)) ^ 0xffff);
	assert(!datagram_size(&hdr, family, frame, hlen, n));
	hdr.gso_type = VIRTIO_NET_HDR_GSO_UDP_L4;
	hdr.gso_size = 32;
	hdr.flags = VIRTIO_NET_HDR_F_NEEDS_CSUM;
	hdr.csum_start = ETH_HLEN+hlen;
	hdr.csum_offset = 6;
	assert(datagram_size(&hdr, family, frame, hlen, n) == 32);
	hdr.csum_start++;
	assert(!datagram_size(&hdr, family, frame, hlen, n));
	hdr.csum_start--;
	udp[6] ^= 1;
	assert(!datagram_size(&hdr, family, frame, hlen, n));
	hdr.flags = VIRTIO_NET_HDR_F_DATA_VALID;
	assert(datagram_size(&hdr, family, frame, hlen, n) == 32);
	assert(datagram_size(&hdr, family, frame, hlen, n-4) == 32);
	assert(!datagram_size(&hdr, family, frame, hlen, n-27));
	hdr.gso_size = 0;
	assert(!datagram_size(&hdr, family, frame, hlen, n));
	hdr.gso_size = 32;
	hdr.gso_type = VIRTIO_NET_HDR_GSO_TCPV4;
	assert(!datagram_size(&hdr, family, frame, hlen, n));
}

int main(void)
{
	struct policy p = {0};
	char *valid = "02:00:00:00:00:01,02:00:00:00:00:02";
	char *bad[] = {
		"00:00:00:00:00:00,02:00:00:00:00:02",
		"02:00:00:00:00:01,02:00:00:00:00:01",
		"02:00:00:00:00:01,33:33:00:00:00:FB",
		"02:00:00:00:00:01,invalid"
	};
	char *duplicate[] = {valid, valid};
	assert(!parse_policy(&p, 0, &valid));
	assert(!parse_policy(&p, MAX_PAIRS+1, &valid));
	for (size_t n = 0; n < sizeof(bad)/sizeof(*bad); n++)
		assert(!parse_policy(&p, 1, &bad[n]));
	assert(!parse_policy(&p, 2, duplicate));
	assert(parse_policy(&p, 1, &valid));
	char *rules = NULL;
	size_t len = 0;
	FILE *out = open_memstream(&rules, &len);
	assert(out);
	struct endpoint *c = &p.pair[0].side[MAIN], *d = &p.pair[0].side[IOT];
	assert(inet_pton(AF_INET, "192.0.2.3", c->v4) == 1);
	assert(inet_pton(AF_INET, "198.51.100.4", d->v4) == 1);
	c->n4 = 1;
	emit(out, &p, AF_INET, ACCESS);
	assert(!fflush(out) && !len);
	d->n4 = 1;
	for (int i = ACCESS; i <= PEERS; i++)
		emit(out, &p, AF_INET, i);
	assert(!fclose(out));
	assert(strstr(rules, "02:00:00:00:00:01 . 192.0.2.3 . 198.51.100.4"));
	assert(strstr(rules, "02:00:00:00:00:02 . 198.51.100.4 . 192.0.2.3"));
	assert(strstr(rules, "pairs4 { 192.0.2.3 . 198.51.100.4, 198.51.100.4 . 192.0.2.3 }"));
	assert(strstr(rules, "peers4 { 02:00:00:00:00:01"));
	free(rules);
	segments(V4);
	segments(V6);
	puts("Trusted device policy and UDP receive checks passed");
	return 0;
}
