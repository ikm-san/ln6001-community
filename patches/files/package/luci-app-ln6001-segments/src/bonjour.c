/* SPDX-License-Identifier: GPL-2.0-only */
/* Stateless DNS-SD proxy. Never bridge a packet, learn an address from an RR,
 * or assemble a service from different datagrams. */
#include "bonjour.h"

#include <stdint.h>
#include <string.h>

enum { MAX_PACKET = 9000, MAX_RECORDS = 64, MAX_TTL = 30 };
enum { DNS_A = 1, DNS_PTR = 12, DNS_TXT = 16, DNS_AAAA = 28, DNS_SRV = 33, DNS_ANY = 255 };

static const char *const types[SERVICES] = {
	"\010_airplay\004_tcp\005local", "\005_raop\004_tcp\005local",
	"\004_hap\004_tcp\005local", "\004_hap\004_udp\005local"
};

struct name {
	size_t len;
	unsigned char wire[255];
};

struct packet {
	const unsigned char *p;
	size_t len;
	unsigned char starts[(MAX_PACKET + 7) / 8];
};

struct record {
	uint16_t owner, type, data, len;
	uint32_t ttl;
};

struct service {
	struct name instance;
	const unsigned char *port, *txt;
	unsigned txtlen, ttl;
};

static unsigned get16(const unsigned char *p)
{
	return (unsigned)p[0] << 8 | p[1];
}

/* Keep wire labels intact. A literal dot in an instance is not a separator.
 * Compression may reference only a previously parsed name boundary. */
static int read_name(struct packet *m, size_t *pos, size_t end, struct name *n)
{
	size_t off = *pos, start = off, used = 0;
	unsigned jumps = 0;

	while (off < end) {
		unsigned l = m->p[off];
		m->starts[off / 8] |= 1u << (off % 8);
		if (l >= 192) {
			if (end - off < 2 || ++jumps > 32)
				return 0;
			size_t ref = get16(m->p + off) & 0x3fff;
			if (ref >= start || !(m->starts[ref / 8] & (1u << (ref % 8))))
				return 0;
			if (jumps == 1)
				*pos = off + 2;
			end = start;
			start = off = ref;
			continue;
		}
		if (l > 63 || l + 1 > end - off || l + 1 > sizeof(n->wire) - used)
			return 0;
		memcpy(n->wire + used, m->p + off, l + 1);
		used += l + 1;
		off += l + 1;
		if (!l) {
			if (!jumps)
				*pos = off;
			n->len = used;
			return 1;
		}
	}
	return 0;
}

static unsigned fold(unsigned c)
{
	return c >= 'A' && c <= 'Z' ? c + ('a' - 'A') : c;
}

static int same(const unsigned char *a, const unsigned char *b, size_t len)
{
	for (size_t i = 0; i < len; i++)
		if (fold(a[i]) != fold(b[i]))
			return 0;
	return 1;
}

static int kind(const struct name *n, int instance)
{
	size_t first = instance ? n->wire[0] + 1u : 0;
	if (first >= n->len)
		return -1;
	for (size_t i = 1; i < first; i++)
		if (n->wire[i] < 32 || n->wire[i] == 127)
			return -1;
	for (int i = 0; i < SERVICES; i++)
		if (n->len - first == strlen(types[i]) + 1 &&
		    same(n->wire + first, (const unsigned char *)types[i], n->len - first))
			return i;
	return -1;
}

static int read_record(struct packet *m, size_t *pos, struct record *rr,
		       struct name *owner, struct name *target)
{
	rr->owner = *pos;
	if (!read_name(m, pos, m->len, owner) || m->len - *pos < 10)
		return 0;
	const unsigned char *h = m->p + *pos;
	rr->type = (get16(h + 2) & 0x7fff) == 1 ? get16(h) : 0;
	rr->ttl = (uint32_t)get16(h + 4) << 16 | get16(h + 6);
	rr->len = get16(h + 8);
	size_t p = rr->data = *pos + 10;
	if (rr->len > m->len - p)
		return 0;
	*pos = p + rr->len;
	switch (rr->type) {
	case DNS_SRV:
		if (rr->len < 7)
			return 0;
		p += 6;
		/* fall through */
	case DNS_PTR:
		return read_name(m, &p, *pos, target) && p == *pos;
	case DNS_TXT:
		/* DNS-SD TXT strings contain opaque data, including binary values. */
		while (p < *pos)
			p += 1u + m->p[p];
		return p == *pos && rr->len != 0;
	case DNS_A:
		return rr->len == 4;
	case DNS_AAAA:
		return rr->len == 16;
	default:
		return 1;
	}
}

/* Accept one complete, unambiguous instance per requested service. Keep
 * candidate offsets so SRV/TXT may precede their PTR. Ignore authority RRs. */
static int parse(const unsigned char *p, size_t len, int mask, struct service *s)
{
	if (!p || len < 12 || len > MAX_PACKET)
		return 0;
	unsigned flags = get16(p + 2), nq = get16(p + 4), na = get16(p + 6);
	unsigned ns = get16(p + 8), nr = na + ns + get16(p + 10);
	if (nq > MAX_RECORDS || nr > MAX_RECORDS ||
	    (s ? (flags != 0x8400 && flags != 0x8000) : flags != 0))
		return 0;

	struct packet m = { .p = p, .len = len };
	struct record links[MAX_RECORDS];
	struct name owner, target;
	size_t pos = 12, count = 0;
	int found = 0;

	for (unsigned i = 0; i < nq; i++) {
		if (!read_name(&m, &pos, len, &owner) || len - pos < 4)
			return 0;
		unsigned type = get16(p + pos), cls = get16(p + pos + 2) & 0x7fff;
		pos += 4;
		if (s || cls != 1)
			continue;
		int k = -1;
		if (type == DNS_PTR || type == DNS_ANY)
			k = kind(&owner, 0);
		if (k < 0 && (type == DNS_SRV || type == DNS_TXT || type == DNS_ANY))
			k = kind(&owner, 1);
		if (k >= 0)
			found |= 1 << k;
	}
	for (unsigned i = 0; i < nr; i++) {
		struct record rr;
		if (!read_record(&m, &pos, &rr, &owner, &target))
			return 0;
		if (!s || (i >= na && i < na + ns))
			continue;
		if (rr.type == DNS_SRV || rr.type == DNS_TXT) {
			links[count++] = rr;
			continue;
		}
		if (rr.type != DNS_PTR || i >= na)
			continue;
		int k = kind(&owner, 0);
		if (k < 0 || !(mask & (1 << k)))
			continue;
		if (kind(&target, 1) != k || s[k].instance.len || !rr.ttl)
			return 0;
		s[k].instance = target;
		s[k].ttl = rr.ttl < MAX_TTL ? rr.ttl : MAX_TTL;
		found |= 1 << k;
	}
	if (pos != len)
		return 0;
	if (!s)
		return found;

	for (size_t i = 0; i < count; i++) {
		const struct record *r = &links[i];
		size_t off = r->owner;
		if (!read_name(&m, &off, len, &owner))
			return 0;
		int k = kind(&owner, 1);
		if (k < 0 || !(found & (1 << k)) || owner.len != s[k].instance.len ||
		    !same(owner.wire, s[k].instance.wire, owner.len))
			continue;
		if (r->ttl < s[k].ttl)
			s[k].ttl = r->ttl;
		if (r->type == DNS_TXT) {
			if (s[k].txt)
				return 0;
			s[k].txt = p + r->data;
			s[k].txtlen = r->len;
		} else {
			off = r->data + 6;
			if (s[k].port || !get16(p + off - 2) ||
			    !read_name(&m, &off, r->data + r->len, &target) ||
			    target.len != target.wire[0] + 8u ||
			    !same(target.wire + target.len - 7, (const unsigned char *)"\005local", 7))
				return 0;
			s[k].port = p + r->data + 4;
		}
	}
	for (int i = 0; i < SERVICES; i++)
		if (s[i].instance.len && (!s[i].port || !s[i].txt || !s[i].ttl))
			return 0;
	return found;
}

int bonjour_question(const unsigned char *pkt, size_t len)
{
	return parse(pkt, len, 0, NULL);
}

struct writer {
	unsigned char *p;
	size_t used, cap;
};

static void put(struct writer *w, const void *src, size_t len)
{
	if (!w->p || len > w->cap - w->used) {
		w->p = NULL;
		return;
	}
	memcpy(w->p + w->used, src, len);
	w->used += len;
}

static void word(struct writer *w, unsigned n)
{
	unsigned char bytes[2] = { n >> 8, n };
	put(w, bytes, sizeof(bytes));
}

static void header(struct writer *w, unsigned q, unsigned a, unsigned extra)
{
	word(w, 0);
	word(w, a ? 0x8400 : 0);
	word(w, q);
	word(w, a);
	word(w, 0);
	word(w, extra);
}

static unsigned selected(int mask)
{
	unsigned n = 0;
	for (int i = 0; i < SERVICES; i++)
		if (mask & (1 << i))
			n++;
	return n;
}

size_t bonjour_browse(unsigned char *out, size_t cap, int mask)
{
	struct writer w = { out, 0, cap };
	unsigned n = selected(mask);
	if (!n)
		return 0;
	header(&w, n, 0, 0);
	for (int i = 0; i < SERVICES; i++) {
		if (!(mask & (1 << i)))
			continue;
		put(&w, types[i], strlen(types[i]) + 1);
		word(&w, DNS_PTR);
		word(&w, 1);
	}
	return w.p ? w.used : 0;
}

static void record(struct writer *w, const void *name, size_t len, unsigned type,
		   unsigned ttl, size_t rdlen)
{
	put(w, name, len);
	word(w, type);
	word(w, type == DNS_PTR ? 1 : 0x8001);
	word(w, 0);
	word(w, ttl);
	word(w, rdlen);
}

/* This host alias belongs to the selected address, never the advertised
 * hostname. A device cannot claim another .local name across the boundary. */
static size_t alias(unsigned char *dst, const unsigned char *address, size_t len)
{
	static const char hex[] = "0123456789abcdef";
	dst[0] = 8 + 2 * len;
	memcpy(dst + 1, "trusted-", 8);
	for (size_t i = 0; i < len; i++) {
		dst[9 + 2*i] = hex[address[i] >> 4];
		dst[10 + 2*i] = hex[address[i] & 15];
	}
	memcpy(dst + 9 + 2*len, "\005local", 7);
	return 16 + 2*len;
}

size_t bonjour_answer(const unsigned char *pkt, size_t len, unsigned char *out,
		      size_t cap, int mask, const struct in_addr *v4,
		      const struct in6_addr *v6)
{
	const unsigned char *a = (const unsigned char *)v4;
	const unsigned char *b = (const unsigned char *)v6;
	if (a && (!a[0] || a[0] == 127 || (a[0] == 169 && a[1] == 254) || a[0] >= 224))
		a = NULL;
	if (b && (b[0] & 0xe0) != 0x20 && (b[0] & 0xfe) != 0xfc)
		b = NULL;
	if ((!a && !b) || !out || !selected(mask))
		return 0;

	struct service s[SERVICES] = { 0 };
	int found = parse(pkt, len, mask, s);
	if (!found)
		return 0;
	struct writer w = { out, 0, cap < MAX_PACKET ? cap : MAX_PACKET };
	unsigned n = selected(found), ttl = MAX_TTL;
	unsigned char host[48];
	size_t hlen = alias(host, a ? a : b, a ? 4 : 16);

	header(&w, 0, n, 2*n + !!a + !!b);
	for (int i = 0; i < SERVICES; i++) {
		if (!(found & (1 << i)))
			continue;
		if (s[i].ttl < ttl)
			ttl = s[i].ttl;
		record(&w, types[i], strlen(types[i]) + 1, DNS_PTR, s[i].ttl, s[i].instance.len);
		put(&w, s[i].instance.wire, s[i].instance.len);
	}
	for (int i = 0; i < SERVICES; i++) {
		if (!(found & (1 << i)))
			continue;
		const struct name *name = &s[i].instance;
		record(&w, name->wire, name->len, DNS_SRV, s[i].ttl, 6 + hlen);
		word(&w, 0);
		word(&w, 0);
		put(&w, s[i].port, 2);
		put(&w, host, hlen);
		record(&w, name->wire, name->len, DNS_TXT, s[i].ttl, s[i].txtlen);
		put(&w, s[i].txt, s[i].txtlen);
	}
	if (a) {
		record(&w, host, hlen, DNS_A, ttl, 4);
		put(&w, a, 4);
	}
	if (b) {
		record(&w, host, hlen, DNS_AAAA, ttl, 16);
		put(&w, b, 16);
	}
	return w.p ? w.used : 0;
}
