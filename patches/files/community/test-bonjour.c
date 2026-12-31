/* SPDX-License-Identifier: GPL-2.0-only */
/* cc -std=c99 -Wall -Wextra -Werror -Ipackage/luci-app-ln6001-segments/src \
 *   community/test-bonjour.c package/luci-app-ln6001-segments/src/bonjour.c */
#include "bonjour.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

#define SIZE(a) (sizeof(a) - 1)
#define AIR "\010_airplay\004_tcp\005local\0"
#define RA "\005_raop\004_tcp\005local\0"
#define TCP "\004_hap\004_tcp\005local\0"
#define UDP "\004_hap\004_udp\005local\0"
#define ROOM "\011TV.\xe5\xb1\x85\xe9\x96\x93"
#define IN "\0\001"
#define UNIQUE "\200\001"
#define PTR "\0\014" IN
#define TXT "\0\020" UNIQUE
#define SRV "\0\041" UNIQUE
#define LONG "\0\0\0\170"
#define SHORT "\0\0\0\011"
#define TTL30 "\0\0\0\036"
#define HOST "\020trusted-c000022d\005local\0"
#define ATTR "\0\006\005key=\0"

static const unsigned char response[] =
	"\031\027\204\0\0\0\0\001\0\0\0\004"
	/* PTR at 12, instance at 43, local suffix at 26. */
	AIR PTR "\377\377\377\376\0\014" ROOM "\300\014"
	/* SRV at 55, claimed host at 73. */
	"\300\053" SRV LONG "\0\017\0\003\0\002\033\130\006router\300\032"
	/* TXT at 82 contains a binary value. */
	"\300\053" TXT SHORT ATTR
	/* These claims must not survive. */
	"\300\111\0\001" UNIQUE LONG "\0\004\313\0\161\011"
	"\006secret\300\032" TXT LONG "\0\004\003x=y";

static const unsigned char expected[] =
	"\0\0\204\0\0\0\0\001\0\0\0\004"
	AIR PTR SHORT "\0\037" ROOM AIR
	ROOM AIR SRV SHORT "\0\036\0\0\0\0\033\130" HOST
	ROOM AIR TXT SHORT ATTR
	HOST "\0\001" UNIQUE SHORT "\0\004\300\0\002\055"
	HOST "\0\034" UNIQUE SHORT "\0\020\375\0\0\0\0\0\0\0\0\0\0\0\0\0\0\007";

#define SRVDATA LONG "\0\017\0\0\0\0\0\120\001x\005local\0"
static const unsigned char multi[] =
	"\0\0\204\0\0\0\0\003\0\0\0\003"
	"\001X" RA TXT LONG "\0\001\0"
	RA PTR LONG "\0\024\001x" RA
	UDP PTR LONG "\0\023\001y" UDP
	"\001y" UDP SRV SRVDATA
	"\001x" RA SRV SRVDATA
	"\001y" UDP TXT LONG "\0\001\0";

static const unsigned char query[] =
	"\025\023\0\0\0\003\0\001\0\0\0\0"
	"\010_AIRPLAY\004_TCP\005LOCAL\0\0\377" UNIQUE
	ROOM "\300\014\0\041" IN
	"\004_hap\300\025\0\014" IN
	/* An unrelated known answer. */
	"\006secret\300\032" TXT LONG "\0\004\003x=y";

static void questions(void)
{
	unsigned char buf[256];
	static const unsigned char browse[] =
		"\0\0\0\0\0\002\0\0\0\0\0\0" AIR PTR TCP PTR;
	static const unsigned char follow[] =
		"\0\0\0\0\0\001\0\0\0\0\0\0" ROOM UDP "\0\020" IN;
	assert(bonjour_question(query, SIZE(query)) == (AIRPLAY | HAP_TCP));
	size_t n = bonjour_browse(buf, sizeof(buf), bonjour_question(query, SIZE(query)));
	assert(n == SIZE(browse) && !memcmp(buf, browse, n));
	for (size_t i = 0; i < SIZE(query); i++)
		assert(!bonjour_question(query, i));
	assert(!bonjour_question(response, SIZE(response)));
	assert(!bonjour_question(NULL, 12));
	assert(!bonjour_browse(buf, sizeof(buf), 16));
	assert(!bonjour_browse(NULL, sizeof(buf), 1));
	for (int mask = 1; mask <= 15; mask++) {
		n = bonjour_browse(buf, sizeof(buf), mask | 16);
		assert(n && bonjour_question(buf, n) == mask);
		assert(!bonjour_browse(buf, n - 1, mask));
		assert(bonjour_browse(buf, n, mask) == n);
	}
	memcpy(buf, follow, SIZE(follow));
	for (unsigned i = 0; i < 256; i++) {
		buf[SIZE(follow) - 3] = i;
		assert(bonjour_question(buf, SIZE(follow)) ==
		       (i == 16 || i == 33 || i == 255 ? HAP_UDP : 0));
	}
	buf[SIZE(follow) - 1] = 3;
	assert(!bonjour_question(buf, SIZE(follow)));
	memcpy(buf, browse, SIZE(browse));
	buf[13] = 'z';
	assert(bonjour_question(buf, SIZE(browse)) == HAP_TCP);
	buf[2] = 2;
	assert(!bonjour_question(buf, SIZE(browse)));
}

static void answers(void)
{
	struct in_addr a, bad4;
	struct in6_addr b, bad6;
	unsigned char out[2048], in[2048];
	assert(inet_pton(AF_INET, "192.0.2.45", &a) == 1);
	assert(inet_pton(AF_INET6, "fd00::7", &b) == 1);
	assert(inet_pton(AF_INET, "169.254.1.1", &bad4) == 1);
	assert(inet_pton(AF_INET6, "fe80::1", &bad6) == 1);
#define ANSWER(p, len, mask, ip4, ip6) bonjour_answer(p, len, out, sizeof(out), mask, ip4, ip6)
	size_t n = ANSWER(response, SIZE(response), AIRPLAY, &a, &b);
	assert(n == SIZE(expected) && !memcmp(out, expected, n));
	assert(!ANSWER(query, SIZE(query), 15, &a, &b));
	assert(!ANSWER(response, SIZE(response), RAOP, &a, &b));
	assert(!ANSWER(response, SIZE(response), 0, &a, &b));
	assert(!ANSWER(response, SIZE(response), 15, NULL, NULL));
	assert(!ANSWER(response, SIZE(response), 15, &bad4, &bad6));
	assert(!bonjour_answer(response, SIZE(response), NULL, n, 15, &a, &b));
	for (size_t i = 0; i < SIZE(response); i++)
		assert(!ANSWER(response, i, 15, &a, &b));
	for (size_t i = 0; i < n; i++) {
		out[i] = 0xa5;
		assert(!bonjour_answer(response, SIZE(response), out, i, 15, &a, &b));
		assert(out[i] == 0xa5);
	}
	assert(bonjour_answer(response, SIZE(response), out, n, 15, &a, &b) == n);
	assert(!memcmp(out, expected, n));
	n = ANSWER(response, SIZE(response), AIRPLAY, &a, &bad6);
	assert(n && out[11] == 3 && !memcmp(out + n - 4, &a, 4));
	n = ANSWER(response, SIZE(response), AIRPLAY, NULL, &b);
	assert(n && out[11] == 3 && !memcmp(out + n - 16, &b, 16));
	n = ANSWER(multi, SIZE(multi), 15, &a, NULL);
	assert(n && out[7] == 2 && out[11] == 5);
	assert(!memcmp(out + 12, RA PTR TTL30, SIZE(RA PTR TTL30)));
	n = ANSWER(multi, SIZE(multi), HAP_UDP, &a, NULL);
	assert(n && out[7] == 1 && out[11] == 3);
	assert(!memcmp(out + 12, UDP PTR TTL30, SIZE(UDP PTR TTL30)));

	/* A malformed or incomplete RR graph must not yield a partial reply. */
	static const unsigned char invalid[][2] = {
		{2, 0x86}, {3, 3}, {5, 65}, {7, 65}, {11, 5}, {12, 64},
		{42, 11}, {43, 0}, {44, 1}, {54, 0}, {54, 13}, {54, 21},
		{54, 43}, {54, 55}, {56, 12}, {66, 14}, {81, 21}, {84, 1},
		{91, 0}, {94, 7}
	};
	for (size_t i = 0; i < sizeof(invalid) / sizeof(invalid[0]); i++) {
		memcpy(in, response, SIZE(response));
		in[invalid[i][0]] = invalid[i][1];
		assert(!ANSWER(in, SIZE(response), AIRPLAY, &a, &b));
	}
	memcpy(in, response, SIZE(response));
	in[SIZE(response)] = 0;
	assert(!ANSWER(in, SIZE(response) + 1, AIRPLAY, &a, &b));
	in[11] = 5;
	memcpy(in + SIZE(response), response + 82, 18);
	assert(!ANSWER(in, SIZE(response) + 18, AIRPLAY, &a, &b));
	in[SIZE(response) + 16] = 'q';
	assert(!ANSWER(in, SIZE(response) + 18, AIRPLAY, &a, &b));
#undef ANSWER
}

int main(void)
{
	questions();
	answers();
	puts("Bonjour discovery checks passed");
	return 0;
}
