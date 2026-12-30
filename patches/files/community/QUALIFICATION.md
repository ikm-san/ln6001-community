# LN6001 OpenWrt Community Firmware 261231 test results

## Installation and networking

Two LN6001-JP routers were upgraded from 261230 using LuCI with **Keep settings**
checked, satellite first. Both acknowledged the new slot and retained their
previous installation in the other slot. The mesh pairing and the three client
Wi-Fi profiles survived the update. The routers reconnected on 5 and 6 GHz
without another WPS press. Auto-IPoE reconnected automatically.

A computer on the satellite received its lease from the main router. It
completed three IPv4 and three IPv6 HTTPS requests on each of three paths
through the wireless backhaul, using 5 GHz Wi-Fi, LAN1 and LAN3 in turn.
Full-size 1500-byte IPv4 packets from the Wi-Fi client reached both ends of
the backhaul without fragmentation. LAN2 provided local management.

## Roaming and additional satellites

All three bands on both routers advertised fast transition and listed the
expected neighbors. The test computer responded to transition requests but
stayed on the same access point. Client handoffs and setups with more than
one satellite were tested in simulation only. The
[mesh guide](README.md#pairing-ln6001-routers) describes the setup.

## SQM

LuCI showed the WAN queue disabled with CAKE selected on both routers.
In an isolated test on the main router, IPv4 over IPv6 and native IPv6
shared the configured 2 Mbit/s upload and 4 Mbit/s download limits.
Stopping SQM restored the original test queues. The live internet connection
was excluded from this rate test.

## Published 261230 baseline

The following checks and limits refer to the two-node release only.

### Installation and networking

- Validate the factory and sysupgrade images against the same build and
  the package list. Check that mwan3 and the LuCI app are installed and
  that mwan3 stays off at startup.
- For an update from 261228, use the sysupgrade image with **Keep settings**
  selected. Compare the saved settings and confirm boot acknowledgement.
- For Auto-IPoE, check the active connection after a restart. Test DNS and
  separate IPv4 and IPv6 HTTPS connections from a client on the satellite.
  The satellite WAN and both LAN4 ports must remain disconnected.

### Coverage and limits

The wireless tests cover two LN6001-JP units, 5 GHz and 6 GHz backhaul,
three-band settings synchronization and recovery after a restart.
Client association can survive an interruption in forwarding. A link
transition or a controller restart can temporarily interrupt internet access.

On a clean satellite installation, a deliberately interrupted Bluetooth
exchange succeeded on the second short WPS press on the main router.
The satellite stayed on the same boot within the original five-minute window.
Upgrading the controller retained the pairing and all three Wi-Fi profiles.
The satellite client passed DHCP, DNS, IPv4 and IPv6 HTTPS and ping checks
with the satellite WAN disconnected.

Independent wired throughput and live radar recovery remain unverified.
The A/B checks use disposable storage for fault simulation. They cannot demonstrate recovery
from every power interruption. For stock recovery, use the
[specified Linksys image](release/ROLLBACK.md).
