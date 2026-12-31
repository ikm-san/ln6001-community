/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LN6001_TRUST_H
#define LN6001_TRUST_H

#include <stdint.h>
#include <netinet/in.h>

#define MAX_PAIRS 16
#define MAX_ADDRS 6
#define MAIN_BR "br-lan"
#define IOT_BR "br-ln_iot"
#define LEASE_MS 10000
#define REFRESH_MS 4000

enum side { MAIN, IOT, N_SIDES };

struct endpoint {
	uint8_t mac[6];
	uint8_t n4, n6;
	struct in_addr v4[MAX_ADDRS];
	struct in6_addr v6[MAX_ADDRS];
};

struct grant {
	struct endpoint side[N_SIDES];
};

struct policy {
	unsigned count;
	struct grant pair[MAX_PAIRS];
};

int64_t monotime(void);
void discovery(int socket_fd, unsigned int main_index, unsigned int iot_index);
#endif
