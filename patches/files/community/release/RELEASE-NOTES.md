# LN6001 OpenWrt Community Firmware 261231

Based on OpenWrt SNAPSHOT (`30e256f721`) for the Linksys Velop WRT Pro 7 (LN6001 / MBE70WRT).

## New in 261231

- SQM with CAKE is available in **Network → SQM QoS**. It starts disabled.
  On the main router, check the WAN interface and set upload and download
  rates in kbit/s before enabling the queue. Leave it off on satellites.
- LN6001-JP supports up to three satellites and 802.11k/v/r roaming.
  Each client decides when to move. Testing on physical routers covered
  one satellite. See the [test results](../QUALIFICATION.md).
- The satellite can now bridge wired clients on LAN1 and LAN3 to the main
  network. Check **Status → Mesh** for the port assignments. LAN2 remains
  the local management port. Only LAN4 on the first satellite can be
  connected to LAN4 on the main router.

On LN6001-JP, the [recovery guide](ROLLBACK.md) covers the original Linksys
1.2.0.15 image.

The release includes Auto-IPoE 26.12.28, MAP-E support for an explicit WAN /64
without prefix delegation, and Suricata IPS 0.2.3.

## Installation and updates

For the first installation from stock Linksys firmware, select
`-factory.bin` in LuCI and clear **Keep settings**. This clears the current
configuration. For updates from Community Firmware 261228 or 261230,
select the 261231 `-sysupgrade.bin` and leave **Keep settings** checked.

For an existing mesh, disconnect LAN1 and LAN3 and use LAN2 for satellite
management. Update the satellite first. Once it reconnects, update the
main router. Keep settings on both devices to preserve the pairing.

See the [installation guide](INSTALL.md) and [recovery guide](ROLLBACK.md).

## Bluetooth mesh pairing (LN6001-JP)

1. Place a freshly installed or factory-reset satellite next to the main router in a private area. Leave LAN4 unplugged on the main router and WAN, LAN1, LAN3 and LAN4 unplugged on the satellite.
2. Within five minutes of the satellite’s first boot, briefly press WPS **once on the main router only**. The satellite joins automatically. Wi-Fi pauses while the settings are applied.
3. Check **Status → Mesh** in LuCI. If the exchange was interrupted, wait for the attempt to end, then briefly press WPS on the main router again. Up to three join attempts share the original five minutes. A normal restart does not reopen the window.

For each additional satellite, select **Add satellite** in **Status → Mesh**
on the main router during the new satellite’s first five minutes, or hold
WPS on the main router for 3–8 seconds and release. Pair one unit at a time.

Bluetooth proximity cannot verify device ownership. Cancellation or competing controllers end discovery.

See the [pairing guide](../README.md#pairing-ln6001-routers) for port roles, fixed channels and Ethernet backhaul. Traffic may pause during recovery.

## Wireless

The factory region controls Wi-Fi setup. The build keeps calibration,
DFS channel checks, radar exclusions, 6 GHz preferred scanning channels
and the ath12k transmit power correction. Fresh setup waits for
radio discovery before applying the individual factory network settings.

## Services

- Multi-WAN (mwan3) and its LuCI controls remain installed. Startup is off
  by default to avoid interfering with single-WAN Auto-IPoE. If you use
  multiple WANs, review the policies and service state after upgrading.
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
