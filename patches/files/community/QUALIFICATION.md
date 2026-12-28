# LN6001 Community Firmware 261228 test results

## Installation and recovery

The factory image passed offline validation. The stock LuCI installation
procedure was tested on Linksys 1.2.0.15 using an earlier development
build. A clean stock installation and a return to stock have not been
tested with the exact 261228 image. The 82 offline A/B checks do not
establish automatic recovery after a power interruption.

Use the [stock installation guide](release/INSTALL.md) and read the
[recovery precautions](release/ROLLBACK.md) first.

## Connectivity

I tested the installed firmware on an OCN /64 line without prefix
delegation. After a normal reboot the router acknowledged boot, cleared
the counter and restored IPv4 and IPv6 without manual changes. Both
HTTPS checks passed by 49.4 seconds. A wired client also passed both.
The firewall matched all 63 assigned ranges for each of TCP, UDP and
ICMP. This was a connectivity test, not a throughput measurement.

On a delegated /56 line I compared the network updates with changes
suppressed. They matched the existing working configuration. I did
not install this release on that router.

## Device checks

All 402 installed package versions matched the manifest. SSH, LuCI,
the two service pages and JP radio settings passed. Development tests
covered a 5 GHz mesh profile transfer. Physical button pairing,
sustained inspection throughput on independent wired endpoints and
real radar recovery remain unverified.
