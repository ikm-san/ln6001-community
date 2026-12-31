/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LN6001_BONJOUR_H
#define LN6001_BONJOUR_H

#include <arpa/inet.h>
#include <stddef.h>

enum {
	AIRPLAY = 1,
	RAOP = 2,
	HAP_TCP = 4,
	HAP_UDP = 8,
	SERVICES = 4
};

/* The caller checks interfaces, checks the sender and maintains
 * the query window. Do not overlap input and output buffers. Zero means
 * ignore the datagram, including when a complete reply would not fit. */
int bonjour_question(const unsigned char *pkt, size_t len);
size_t bonjour_browse(unsigned char *out, size_t cap, int mask);
size_t bonjour_answer(const unsigned char *pkt, size_t len, unsigned char *out,
		      size_t cap, int mask, const struct in_addr *v4,
		      const struct in6_addr *v6);

#endif
