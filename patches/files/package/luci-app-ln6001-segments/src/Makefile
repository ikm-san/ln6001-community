# SPDX-License-Identifier: GPL-2.0-only
CC ?= cc

compile: ln6001-trust

ln6001-trust: trust.c discovery.c bonjour.c trust.h bonjour.h
	$(CC) $(CPPFLAGS) $(CFLAGS) -Wall -Wextra -o $@ trust.c discovery.c bonjour.c $(LDFLAGS)

install: compile
	install -d $(DESTDIR)/usr/libexec
	install -m 0755 ln6001-trust $(DESTDIR)/usr/libexec/

clean:
	rm -f ln6001-trust

.PHONY: compile install clean
