# LN6001 Community Firmware 261228

This first release brings OpenWrt to the Linksys Velop WRT Pro 7 (LN6001).
It includes Auto-IPoE 26.12.28, MAP-E support for an explicit WAN /64
without prefix delegation, and Suricata IPS 0.2.3.

## Installation and updates

For the first installation from stock Linksys firmware, select
`-factory.bin` in LuCI and clear **Keep settings**. This clears the current
configuration. For updates from Community Firmware 261228 to a later
release, select the new release’s `-sysupgrade.bin` and leave **Keep settings** checked.

See the [installation guide](INSTALL.md) and [recovery guide](ROLLBACK.md).

## Wireless

The factory region controls Wi-Fi setup. The build keeps calibration,
DFS channel checks, radar exclusions, 6 GHz preferred scanning channels
and the ath12k transmit power correction. Fresh setup now waits for
radio discovery before applying the individual factory network settings.

## Services

- Adblock starts off on clean installations. HaGeZi TIF Mini is selected.
  The optional [TOFU Japanese filter](https://github.com/tofukko/filter)
  is unchecked and subject to noncommercial terms. DNS filtering handles
  whole domains only. Browser exceptions may behave differently.
- The full profile includes Suricata. The four APKs have a separate matching source archive.
  Inspection and blocking start off. Check time, available memory,
  network selection and rule updates before enabling them. Traffic can
  pass uninspected during an engine restart. A full queue can drop packets.
- Transparent proxy support is present. Redirection requires a separate
  proxy service and firewall policy.
- The internet LED reports probe results. White means IPv4 and IPv6,
  green means IPv4 only, blue means IPv6 only and red means neither.
  ICMP filtering can affect the indication.

See the [test results](../QUALIFICATION.md) for installation and WAN coverage.
