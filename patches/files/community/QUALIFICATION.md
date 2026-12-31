# LN6001 OpenWrt Community Firmware 270101 qualification

Two LN6001-JP routers ran the release candidate with these mesh services.
Both upgraded through LuCI, satellite first, preserved the settings and pairing,
acknowledged the new slot and retained the previous installation on the other slot.
Both showed simultaneous 160 MHz and 320 MHz links after restart. Auto-IPoE
reconnected. A Wi-Fi client on the satellite completed three HTTPS requests
over each IP family and three full-size IPv4 probes over the wireless backhaul.

Two controlled 160 → 80 → 160 MHz trials interrupted both IP families.
The longest gaps were 10.5 and 10.15 seconds. Neither run lost packets in the
last 40 seconds. This exercised a width change, not a simulated radar event.

On the same two routers, AI, IoT and guest IPv4 clients reached the internet
over HTTPS. ICMP probes to live clients on the main LAN and the other two
restricted networks were blocked in all nine directions. Cross-node guest
checks used one Wi-Fi client and a separate endpoint on the satellite bridge.
Two wireless clients on the same AP were not tested.

The hardware results apply to the candidate before the final release label.
The stock installation and return procedures carry forward from earlier releases.
