# LN6001 OpenWrt Community Firmware 270102 qualification

## Network segments and Trusted Devices

Testing used two LN6001-JP routers with a wireless MLO backhaul. Six test
clients on the two routers represented the main, IoT and AI networks.
The main router had a /56 delegation. Each active network had a separate
/64 on the link. An allocation test also covered smaller delegations,
including a single /64. Only the main LAN receives that /64.

With the new service staged on both routers, 240 IPv4 and IPv6 connection
checks covered access off, pairs on opposite nodes, pairs on the same node
and removal of the pairs. The clients could reach the Internet. Only the
selected main LAN clients could initiate connections to their paired IoT
devices. Removing a pair stopped established TCP and UDP traffic. Changing
the destination device at the same address blocked delivery to the replacement.

A separate Wi-Fi client joined AI and IoT on each router in turn. It
reached the Internet over IPv4 and IPv6 in all four cases. The main LAN
received none of the test connections from those networks.

Eighteen Bonjour checks used generated service queries and responses.
They included both IP families, discovery off, other clients, unrelated
service types, incorrect hop limits and revocation. This does not establish
compatibility with a particular phone, speaker or home hub. Some accessories
require both devices to be on the same subnet.

## Release checks

1. On a paired system, back up settings and update the satellite first.
   Verify its boot slot, saved settings and wireless links. Update the main
   router and check automatic reconnection, the previous slot and IPv4 and
   IPv6 Internet access through the satellite.
2. Open **Network → Trusted Devices** on each node. Both options start off.
   Make changes on the main router. Verify that a phone can reach only the
   selected accessory, that unpaired devices cannot initiate local access
   and that removing the last pair disables both options.
3. With a /56 delegation and the main LAN set to request /56, create two
   downstream /64 networks. Verify that all three on-link routes are /64
   and do not overlap. Remove both downstream interfaces in one reload.
   Confirm that the main LAN again receives /56 and keeps its /64 route.
4. Check the access controls again after a firewall reload. Keep flow
   offloading disabled when using a device pair.

The stock installation and return procedures carry forward from earlier
releases. A fixed channel width remains subject to country and DFS limits.
