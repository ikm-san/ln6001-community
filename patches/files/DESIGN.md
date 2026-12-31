# LN6001 Community LuCI

Owners use LuCI to check the router, connect it and change one service at a time.
The first decision on a service page is whether it is running and safe to change.
Use the pinned LuCI form and view components and the Bootstrap theme.
[Build instructions](community/README.md) identify the feed revisions.

## Components and layout

Use the standard LuCI menu, section headings, field labels, descriptions,
validation, buttons and pending changes bar. Keep the theme's font, color,
spacing, focus and control sizing. These come from the LuCI feed at
`modules/luci-base/htdocs/luci-static/resources/form.js`, `ui.js` and
`themes/luci-theme-bootstrap/htdocs/luci-static/bootstrap/`.
Keep any extra styling within its own application. Prefer a vertical group of
labeled fields on narrow screens. Dense event rows may stack under their column
labels when the complete table no longer fits. Keep the same reading order in
both layouts. Long Japanese names and IPv6 addresses must wrap within the view.

## State and safety

* Driver and factory records decide radio availability. A view may narrow the
  choices, never override a country, channel restriction, calibration or DFS.
* [Network segments](package/luci-app-ln6001-segments/htdocs/luci-static/resources/view/network/ln6001-segments.js) uses the current
  network, wireless, DHCP and firewall configuration. Check for conflicts
  again at save time. Keep the administrator's existing networks intact.
  Stage changes for the normal LuCI confirmation flow.
* A service setting and its current status are different. Report unavailable
  status in text. A failed refresh must never be shown as protection working.
  Treat network data as text. Keep passwords masked and out of notifications.
* Read-only users can check status without creating pending settings. Preserve
  native keyboard order and focus indicators. Keep a recovery action next to
  any actionable error.

## Review

Render English and Japanese with the pinned components. Check 320 and 390 pixel
phones, desktop and both sides of any new breakpoint. Use Tab, Space and Enter.
Try a long label, failed status request, read-only access and an interrupted
save. Confirm that reset preserves the original configuration. Use disposable
data for interaction checks and record real radio and WAN results separately.

## Independent service pages

Keep Internet Settings and Suricata IPS in their own applications. Leave
the LuCI Overview unchanged. Use the original Auto-IPoE UI unchanged,
including its styling. Make future Internet Settings changes in the
original module so all builds share the same interface.

For Suricata IPS, keep queue losses
separate from security events and compare only consecutive observations
from the same listener. Filtering recent events must preserve pending edits.

For Suricata status, align labels and values in plain rows with subtle
horizontal separators. Keep radio inputs visible. Avoid decorative side
stripes, status pills, inset accents and tinted selection tiles.

Use the existing LuCI flash dialog for stock recovery. Name the stock version,
state that settings are cleared and disable settings retention and forced recovery.

## Mesh pairing

Use a single short WPS press on the main router. Explain the five-minute
first-boot window without instructing the user to press anything on the satellite.

[Status > Mesh](package/ln6001-community/files/www/luci-static/resources/view/status/ln6001-mesh.js)
shows the current role, observed bands and connected nodes in native LuCI
tables. Clear stale data when a refresh fails. Never display credentials.
Show operating width for each active wireless band. Signal and TX/RX rates
belong to the peer. Hide radio measurements on Ethernet and report missing
readings explicitly. Rates describe the wireless link, not throughput.
Keep the status RPC read-only. Each satellite has its own numbered rows
with its observed bands or wired path. Show actual LAN port roles on the
satellite and keep LAN2 available for management. An enrolled controller
can add a satellite alongside Leave while it has capacity. Offer only
Cancel during enrollment. Hide actions without write access.
Pair, Add and Leave require a native confirmation
that describes the Wi-Fi interruption. Keep Cancel pairing available during
discovery. Preserve keyboard focus across polls. Check both languages on a
phone, including failed reads and a change of state while a dialog is open.

## Network segments

Configure AI and IoT on the controller. Show LAN1 and LAN3 assignments as
native LuCI selectors on each router. LAN2 must stay available for local
management and LAN4 keeps its backhaul role in a mesh. Never convert a
custom VLAN or return a disconnected segment to the main LAN automatically.
Warn about the need to renew addresses. Do not imply IPv6 is usable until
the router has a separate prefix for that segment. Save the AI and IoT
subnets as offsets from the end of the active delegation. No WAN prefix
is required when configuring the networks. Subnet zero stays available
for the main LAN.

## Trusted Devices

Use the native LuCI form under **Network → Trusted Devices** on the controller.
List the main LAN client first and the IoT device second. Allow a typed MAC
address or a known device. Keep Allow access and Smart Home Discovery off
by default. Explain who can start a connection. Pairing two devices does
not give the IoT device access to other clients. AI has no exceptions.
Removing the last pair or disabling access also disables discovery.
Show a reason when access is unavailable. On a satellite, direct the user
to the controller without showing editable fields. Retain the standard
LuCI actions and allow the Japanese Reset label to wrap on narrow screens.

## Community settings

- Mesh keeps the existing controller actions and confirmation dialog. Show the active link widths separately from the width policy. The controller alone can enable automatic changes. Show the airtime estimate per radio only when both counter samples are usable. Explain that a change may interrupt service.
- Network → IPoE SQM presets stages one named queue through the LuCI pending changes bar. Preserve custom queues. Use measured speeds, show both calculated limits and keep shaping off until enabled. Let the standard actions wrap in narrow Japanese layouts.
- System → Community Firmware checks GitHub only on request. Show the installed version and distinguish development builds from published versions. A failed lookup clears the result. Offer the release page and keep installation in the standard firmware workflow.
- Preview exactly the filtered report that will be saved. Reports stay local. Accept only enumerated states and coarse ranges, even for unexpected device output. Keep identifiers, addresses, credentials and raw logs out of the report.
