# LN6001 OpenWrt Community Firmware 261230 checks

## Installation and networking

- Validate the factory and sysupgrade images against the same build and
  the package list. Check that mwan3 and the LuCI app are installed and
  that mwan3 stays off at startup.
- For an update from 261228, use the sysupgrade image with **Keep settings**
  selected. Compare the saved settings and confirm boot acknowledgement.
- For Auto-IPoE, check the active connection after a restart. Test DNS and
  separate IPv4 and IPv6 HTTPS connections from a client on the satellite.
  The satellite WAN and both LAN4 ports must remain disconnected.

## Coverage and limits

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
