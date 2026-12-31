# Building LN6001 OpenWrt Community Firmware

Community Firmware 270102 uses
OpenWrt SNAPSHOT `396cb9911d` and Linux 6.18.71.
For installation, use the [installation and update guide](release/INSTALL.md).
See the [test results](QUALIFICATION.md) for coverage and limitations.
Both profiles include transparent proxy support. The full profile includes
Suricata IPS 0.2.5.

## Source and local inputs

Start with [OpenWrt 396cb99](https://github.com/openwrt/openwrt/commit/396cb9911d3bb5602696c0963861c1ebc3672c72)
and the changes in this tree. Use the standard OpenWrt build prerequisites on
Linux. When using WSL, build on the Linux filesystem with only absolute
Linux directories in PATH. Windows paths containing spaces can break the
final image assembly. The two public feed pins are in `community/feeds.conf`.
Use a clean checkout on a case-sensitive Linux filesystem without an external config
or a files overlay. The setup script creates `feeds.conf`, replaces
`.config` and checks each feed against its pin. It applies the LuCI, Adblock and
prplMesh changes to their pinned originals.

## First login

On a clean installed system use `root` with the individual factory
administrator password for LuCI and SSH. Change it immediately over a
trusted wired connection. On some units the Wi-Fi and administrator
passwords are identical. Anyone with that Wi-Fi key could also administer
the router until the administrator password is changed.

With valid factory data and three fresh radio profiles, the router
uses the factory SSID and Wi-Fi passphrase on all bands. The 2.4 and
5 GHz APs use WPA2/WPA3 transition mode. The 6 GHz AP requires WPA3
and protected management frames.

New standalone LN6001-JP radio profiles use automatic channel selection.
They request 20 MHz on 2.4 GHz, 160 MHz on 5 GHz and 320 MHz on 6 GHz
when supported. The factory region, DFS checks and 6 GHz preferred scanning
channels still apply. An upgrade that keeps settings preserves existing radio
profiles. Mesh pairing has its own channel and width settings.

Invalid credentials or incomplete radio setup leave APs off. A missing or
invalid factory administrator password locks the blank root account. Keep
local console recovery available.

Test a built image with `./community/test-firstboot` on a Linux host with
Bubblewrap, QEMU user emulation and Python 3 with the crypt module.

## Internet light

White means both IP families responded, green means IPv4 only, blue means
IPv6 only and red means neither responded or no recent status is available.
The controller checks two destinations per family and waits for two matching
samples. A bridged satellite uses the last authenticated controller report.
It clears a stale report after one minute. This indicates uplink reachability.
A client can still have a separate DNS or forwarding problem.

## Profiles and services

The Community release `ikm-san/ln6001-community` at `packages-v1` supplies
Auto-IPoE 26.12.28 and the matching board data. The full profile also uses
the [Suricata v0.2.5 release](https://github.com/ikm-san/openwrt-suricata/releases/tag/v0.2.5).
The checksums are in [suricata.sha256](suricata.sha256).
The firmware build needs no Suricata source checkout.

| Profile | Download packages | Configure |
| --- | --- | --- |
| Community with Suricata | `./community/download-apks` | `./community/configure` |
| Development without Suricata | `./community/download-apks --development` | `./community/configure --development` |

Use Python 3.11 or newer and curl. The helper verifies the versioned
downloads before staging them. If a package is unavailable, stop and
check the release. Do not substitute another version.

For offline staging, put the APKs from the releases in one directory.
Run `./community/download-apks --from-dir /path/to/packages`, adding
`--development` for the two-package profile. Existing input directories
are checked and left intact. If they contain other versions, move them
aside before staging the selected release.

The helper verifies `community/apks.sha256` and, for the full profile,
`community/suricata.sha256`. It stages the two shared files under
`.local/apks/` and the four Suricata files under `.local/suricata/`.
Keep backups, keys and local packages outside version control. Do not use
a `files/` overlay. Verify the separate signing keys against a trusted
copy of each release. The board-data package is unsigned and pinned by SHA-256.

The default rule profile is **IoT and Router**. Inspection and blocking start
disabled. Verify the router clock, selected networks, available memory
and rule update result before enabling either. Rule downloads change
independently of the firmware. Do not mix packages from different builds.

Both profiles include IPv4 and IPv6 TPROXY support for nftables and
iptables, including the `iptables-mod-tproxy` command extension.
The default firewall does not redirect traffic to a proxy.
A proxy service and matching traffic policy must be configured separately.
Suricata uses NFQUEUE for inline inspection. While inspection is active,
a full queue drops excess packets. TCP can retry them. UDP traffic can
lose datagrams. If the listener exits or the health check removes the
queue, forwarding can continue without inspection. Check status in LuCI.

Both profiles include the LuCI tools for network segments, ad blocking,
dynamic DNS, multiple WANs, UPnP, IPsec and Tailscale. They also include
WireGuard, OpenVPN, ZeroTier and network diagnostics. Configure only
the services you use. Network segments can stage separate guest, IoT,
AI and work networks. Validate isolation with real clients on each network
before relying on it. Mesh is opt-in.

In **Network → Network segments**, enable AI or IoT on the controller.
IoT uses `192.168.71.0/24` and AI uses `192.168.74.0/24`. On either mesh node
you can assign LAN1 or LAN3 to an enabled network. Renew the client’s
address after moving it. Keep LAN2 available for management.

Both networks use the WAN firewall zone for internet access. Each needs
a separate delegated `/64` for IPv6 internet. With a single `/64`, the main
LAN keeps it and AI and IoT use IPv4 for internet access. Local IPv6
addresses may still appear on devices.

AI and IoT clients cannot start connections to the main LAN. They are
also isolated from one another.

### Trusted Devices

On the controller, enable IoT in **Network → Network segments** and apply
the change. Open **Network → Trusted Devices**. Add the main LAN phone or
computer first and its IoT accessory second. Choose **Allow access** to
let that client initiate TCP or UDP connections to the accessory on any
port. The accessory can reply. AI has no exceptions. Up to 16 device pairs
are supported. Leave software and hardware flow offloading disabled.

Both **Allow access** and **Smart Home Discovery** start off. If needed,
enable discovery for the selected pairs and use **Save & Apply**.
Only AirPlay, RAOP and HomeKit service queries are supported. Discovery
requires a complete service response. Some products need the same subnet,
extra services or a connection back to the phone. Keep those devices on
the main LAN. This feature does not guarantee playback or pairing.

The router uses MAC addresses and the current IPv4 and IPv6 neighbors on
each network. Connect both devices first. If a device rotates its Wi-Fi
address, update the pair. MAC addresses identify devices on the local
network and do not authenticate them. To revoke access, remove the pair
and apply the change.

### Suricata

For IoT-only inspection, clear individual LAN interface selections and
choose only `IoT (ln_iot)` under LAN zones. Apply the settings and confirm
the main LAN is absent from the active interfaces.
Select IDS for alerts or IPS to also block selected signatures. Check the
active interfaces after applying. The selected zones also limit optional
router DNS inspection. Unselected networks retain their firewall policy.

The image includes mwan3 and its LuCI controls. Startup is disabled by
default so a single WAN can establish IPv6 and MAP-E. For multiple WANs,
configure the interfaces and policies first, then enable the service in
**System → Startup**. After an upgrade, check the service state before
relying on a custom multi-WAN setup.

In **Network → SQM QoS**, the new queue uses the `wan` port, CAKE and
`piece_of_cake.qos`. Traffic shaping starts off. On the main router, enter
download and upload rates in kbit/s for your connection before enabling
the queue. The sample rates are placeholders. The startup script lists
available queue disciplines for LuCI even when shaping is off. Check the
interface if you use a different WAN. Upgrades retain saved SQM settings.

On new installations, Adblock is off with HaGeZi TIF Mini selected.
The optional [TOFU Japanese filter](https://github.com/tofukko/filter)
is unchecked. Select `tofu` in Adblock's Blocklist Feed list, save and
reload Adblock to use it. The router retrieves the list only when selected
and Adblock is running. Only whole-domain blocking rules are supported.
Browser exceptions cannot be reproduced at DNS level. Check the author's
noncommercial terms before use. A nonempty custom feed catalog replaces
the built-in catalog.
Configure RadSecProxy before enabling it in System → Startup. The profile
also includes BlueZ and btmon for Bluetooth diagnostics, procps pkill,
and traffic control modules for VLAN actions, flower and priority queues.
BlueZ does not provide a phone onboarding flow. Read the [installation guide](release/INSTALL.md) before flashing.

## Board data

To prepare the board data locally, supply the original MBE70WRT 1.2.0.15
stock image, OpenWrt apk-tools v3, unsquashfs and the directory containing
the two [public LN6001 templates](https://github.com/openwrt/firmware_qca-wireless/tree/54a48d9628206d41496a09dc935b56c34dd775ea).
Set the three variables below to paths on the build host. The template
directory must contain board-linksys_ln6001.ipq9574 and
board-linksys_ln6001.qcn9274. Use a trusted apk-tools v3 command. The
tested host version was 3.0.10_git20261208. Unprivileged local generation
uses Linux user namespaces. Skip this step if the pinned board package
is already available. Run all commands from the OpenWrt root.

```sh
mkdir -p .local/apks
python3 -B community/build-board-data.py "$STOCK_IMAGE" "$TEMPLATE_DIRECTORY" \
    --apk "$APK_TOOL" --out .local/apks
```

The generator verifies the stock image, selector and public templates.
Version 1.2.0.15-r2 includes every regional board record and regulatory
override in that image. The unit supplies its own calibration. At startup
the device selects the factory region, verifies the selected manifest
against an independent pin, then checks each file. An unknown region or
a mismatch must leave Wi-Fi unavailable.

| Stock set | Integrated 2.4 GHz database | 5 and 6 GHz database |
| --- | --- | --- |
| JP, SG, AH, TW | No separate override | Stock regional override |
| AU, HK | Stock regional override | Stock regional override |
| CA, EU, US | No separate override | Public template default |

AH is a stock directory. The multi-region factory setting uses HK or
TW when selected and otherwise uses SG. The factory JP setting always
uses the JP files. The separate Linux wireless database remains unchanged.
Keep country enforcement, DFS and 6 GHz restrictions enabled. These
checks do not establish certification.

The two input checksums are in `community/apks.sha256`.
The check runs offline during setup, image assembly and verification.
It rejects missing, extra or changed packages. Never regenerate the
pins to silence a failed check. For a reviewed new stock set, update the
independent pins under `package/ln6001-community/files/usr/share/ln6001/`
only after comparing the new inputs with the stock regional directories.

When updating one package, review its source and redistribution terms,
then change its pin independently. For approved downloads, use a fixed
release tag and exact filename. Keep the APKs in the ignored local
directory. Both profiles check the two shared inputs.

## Building from local sources

The firmware build needs no Linksys account, SDK, stock image or signing
service. Supply the packages for your profile. The stock image is
only needed for the separate board-data preparation or comparison steps.

On a machine with fully configured Community feeds, run
`./community/export-feeds /path/to/new/feeds` with an existing parent
directory. This prepares unmodified, single-revision copies of packages
and LuCI without remotes or source checkout configuration.
Keep the complete directory including hidden Git metadata. Check that
the command succeeds before using the export. It contains source code
and is subject to the same distribution review as the original feeds.

On the build machine, put that directory at `feeds/` in a fresh source
tree. Use an empty home directory and the normal commands below.
The configure step verifies the pins, replaces the prplMesh platform
patch in place and applies the reviewed feed changes. Use a fresh feed
export when moving from the earlier split prplMesh patch series.
For a disconnected build, populate `dl/` with the matching OpenWrt
source archives first. A connected preparation machine can use
`make download` after configuration. Never copy an old signing key
into a third-party build. Preserve your own signing identity separately
when maintaining a package repository.

Use a clean build directory for release comparisons. A previous CMake
configuration can retain host-dependent shared library permissions.
The Community target sets CMAKE_INSTALL_SO_NO_EXE explicitly. Compare
file modes and owners along with package versions and the image checks.
A matching package list alone does not establish byte-for-byte identity.

## Build and check

Install the [OpenWrt build prerequisites](https://openwrt.org/docs/guide-developer/toolchain/install-buildsystem)
and use a regular user. The checks also use Python 3.11 or newer, Node.js,
GNU tar, hexdump, unsquashfs, zstd, libzstd.so.1 and libfdt.so.1. Fetching
the pinned feeds and missing public sources requires network access.
Configuration checks the exact feed revisions and patches and stops on
unrelated edits. Standard make builds the profile. Set JOBS to match the
host memory and CPU budget.

To build the development profile, run these commands.

```sh
./community/check-apks --development
./community/configure --development
```

For the full profile, check all six APKs and configure the public feeds.

```sh
./community/check-apks
./community/configure
python3 -B community/test-inputs.py
```

After configuration, build and verify the selected profile. Always rerun
the configure command when switching profiles. It refreshes kernel and
external module build state when the kernel inputs change. If you use
another target, start in a clean OpenWrt tree.

```sh
make -j"${JOBS:-4}" world
python3 -B community/verify.py
python3 -B community/verify-images.py
python3 -B community/test-mlo.py
python3 -B community/test-mesh.py
python3 -B community/test-roam.py
python3 -B community/test-mesh-ports.py
# Enrollment needs the OpenSSL and BlueZ development headers.
python3 -B community/test-mesh-enrollment.py
# Linux with unprivileged user namespaces, iproute2, nftables and ping.
# Use CHECK_LAN4=1 for WireGuard with wg and the kernel module available.
./community/test-mesh-group
python3 -B community/test-dhcp-probe.py
./community/test-region
./community/test-clock
python3 -B community/test-wps.py
node community/test-setup.js
node community/test-segments.js
node community/test-trust.js
node community/test-sqm-presets.js
sh community/test-mesh-width
(
  set -e
  src=package/luci-app-ln6001-segments/src
  testdir=$(mktemp -d)
  trap 'rm -f "$testdir/bonjour" "$testdir/trust" && rmdir "$testdir"' EXIT
  for t in bonjour trust; do
    cc -O2 -std=c99 -Wall -Wextra -Werror -I"$src" \
      "community/test-$t.c" "$src/bonjour.c" -o "$testdir/$t"
    "$testdir/$t"
  done
)
python3 -B community/test-internet.py
python3 -B community/test-upgrade.py \
    --image bin/targets/qualcommbe/ipq95xx/*linksys_ln6001*sysupgrade.bin
```

The MLO tests use the host ucode interpreter produced by the build.
To compare the finished image with the stock radio records and the public
templates independently of the APK generator, run the following additional
check with the original image. To exercise the upgrade checks with target
BusyBox ash, install qemu-user and use the second command.

```sh
python3 -B community/test-board.py "$STOCK_IMAGE"
python3 -B community/test-upgrade.py \
    --image bin/targets/qualcommbe/ipq95xx/*linksys_ln6001*sysupgrade.bin \
    --qemu-root build_dir/target-*/root-qualcommbe
```

These checks read the local build and use disposable test files. The
external utilities called by the emulated shell still run on the host.
None of these commands needs root access or a router. Output is under
`bin/targets/qualcommbe/ipq95xx/`. Keep the results local until
hardware qualification is complete. The previous enlarged RAM image
reset before Linux started. Passing offline checks alone does not establish
that a RAM image can boot. Never upload an initramfs image to an updater.
Do not mix arbitrary snapshot packages or kernel modules with this build.

## What to verify on the device

- Use a separately qualified recovery image under serial supervision.
  Check the boot counter
  and recovery state before each restart. The bootloader can update the
  counter before the interrupt prompt. A RAM boot must leave both saved
  boot selections and the environment unchanged.
- Check the factory region, calibration and all three bands. For JP, test
  simultaneous startup, 6 GHz preferred scanning channels, and a full DFS
  exclusion period across radio restarts. Record any recovery separately.
- Check LuCI setup and dual-stack connectivity. The independent internet
  indicator uses white for both families, green for IPv4, blue for IPv6
  and red when neither probe succeeds. ICMP filtering can affect it.
- Leave prplMesh disabled for ordinary use. Test short and long WPS
  button events separately on an isolated network with disposable settings.
  Verify the station starts with no stored key, negotiates four-address
  operation and passes traffic both ways. Test each band separately.
  Controller discovery and receipt of a profile do not prove that the
  radio applied it. Check the live SSID and reconnect a test client.
  Bluetooth onboarding and physical button operation need separate tests.

### Pairing LN6001 routers

Use factory JP units with the three standard access points enabled. Keep
prplMesh off. Connect management computers to LAN2. Finish pending LuCI
changes. Leave LAN4 unplugged during initial setup. On each new satellite,
also leave WAN, LAN1 and LAN3 unplugged. Use the factory Wi-Fi security settings or WPA3
with required management frame protection. The lower bands also accept
WPA2/WPA3 mixed mode with optional management frame protection.

1. Place a freshly installed or factory-reset satellite next to the main
   router in a private area. During its first five minutes, briefly press WPS
   once on the **main router only**, or select **Pair** in **Status → Mesh**
   on the main router. The satellite listens automatically. If the exchange
   is interrupted, wait for pairing to stop and briefly press WPS again on
   the main router only. Up to three join attempts share the original five
   minutes. Cancellation or competing controllers end discovery. A normal reboot
   or settings-preserving upgrade does not open another listening window.
   Bluetooth discovery uses proximity and cannot verify device ownership.
   Wi-Fi restarts after the exchange. A timeout does not start ordinary WPS.
   For ordinary client WPS, hold the button for 3–8 seconds before pairing
   or press it briefly once paired.
2. Check the roles, the peer, both wireless links and **Applied** on both
   pages. Confirm a wireless client on the satellite gets its address and
   gateway from the controller. LAN2 always provides local management.
   Once the Mesh page lists LAN1 and LAN3 as client ports, they should
   provide the same network as the satellite Wi-Fi. Use them for end
   devices only. Never cable them back to the main LAN or to each other.
   A custom configuration or a connected cable can leave both ports on
   the local management network. Check the page before using either port.
3. Change Wi-Fi names and passwords on the controller. Allow the satellite
   to reconnect before checking all three bands. Keep the private
   backhaul settings unchanged. On 5 GHz the mesh prefers 160 MHz on
   channel 36 when channels 52–64 are eligible for DFS. Allow time for
   radar checks on each node. The 80 MHz fallback keeps channel 36.
   Check that an established 6 GHz link can carry traffic during CAC.
   On 6 GHz the mesh uses PSC channel 37. Each node selects 320, 160
   or 80 MHz once during pairing, using its
   radio capabilities and the permitted JP channel block. Check the
   actual width on both nodes with `iw dev`. Rebooting or upgrading
   preserves the width preference. The Mesh page shows each active
   channel width and the rates reported for the peer. Rates are not additive.
   Automatic width adjustment is off by default. **Use automatic widths**
   in **Status → Mesh** lets the controller narrow the channels when the
   signal stays weak or the channel stays busy. A change can interrupt traffic.
   If the 5 GHz AP reports a persistent disabled state after pairing, the
   service can retry once at 80 MHz without changing the stored preference.
   A running CAC, missing status or a busy channel alone cannot trigger it.

   Keep the paired primary channels fixed. Passive surveys on the two test
   routers reported little or no airtime for the upper 5 GHz subchannels.
   A measurement on channel 36 cannot rank the full 160 MHz block. Independent
   channel selection could strand a satellite during a radar check. Prefer
   wired backhaul where congestion persists. Never shorten CAC or clear a
   radar non-occupancy period to recover a wider link.
4. Connect LAN4 on the controller to LAN4 on the **first satellite**.
   Check that both pages report Ethernet. Unplug the cable and check that
   Wi-Fi takes over. The two paths must never forward at the same time.
5. Restart one router at a time. Check recovery without another WPS
   session. During an outage, check client association separately from
   traffic to the controller. Connect a new client after recovery. Check
   its DHCP lease and both IPv4 and IPv6 at a client MTU of 1500.
   A client can stay associated while traffic
   pauses. Do not use a DFS channel for this fixed-channel test.
6. Restart the controller with a client on the satellite. Check the peer
   identity and both backhaul links again, then verify traffic through the
   controller. Restart the satellite and repeat the checks after it rejoins.
7. Before leaving the mesh, unplug LAN4 and disconnect LAN1 and LAN3
   clients on the satellites. Select **Leave mesh** on each router.
   The controller keeps its Wi-Fi names and passwords. The satellite
   returns to its own settings. Keep configuration backups private.

### Additional satellites

Pair the first satellite before adding another. Each additional satellite
connects directly to the controller over Wi-Fi. Bring up one fresh satellite
at a time. During its first five minutes choose **Add satellite** on the
controller or hold the controller WPS button for 3–8 seconds and release.
A short press after the first pairing still starts ordinary client WPS.
Leave the satellite untouched. The first pair may keep using LAN4.

Check that the new entry shows both bands and **Applied**. There are
three satellite slots in total. LAN4 stays unused on satellites 2 and 3.
The controller keeps a slot for an absent satellite. Leaving on the
controller removes the entire mesh. To replace a saved device, leave on
all the units and pair again.

### Client roaming

The paired client networks enable 802.11k neighbor reports, 802.11v
transition support and 802.11r over-the-air fast transition unless a
custom roaming policy already exists. The client decides when to move.
Test a compatible client between access points with matching network
names and credentials. Verify the BSSID changes, fast transition completes
and IPv4 and IPv6 still work. Test an ordinary client as well. Backhaul
link recovery and client roaming are separate checks.

## A/B safeguards

The running root, kernel selection, boot records and environment must agree
for a persistent boot to be acknowledged. A separate Wi-Fi selection is
accepted only if the two records agree and the two Wi-Fi partitions match
byte for byte. An upgrade checks the layout and both copies again, stages
the inactive kernel and filesystem, verifies readback, then updates the
selectors. It never writes either Wi-Fi partition. A selector failure halts
the upgrade with the device in RAM. Do not interrupt power or force a retry
in that state. Keep the serial log and investigate the saved selectors.
The selector updates are separate writes. Power-loss recovery remains a
hardware test requirement.

### Installing the release

Follow the [installation and update guide](release/INSTALL.md).
Prepare [recovery access](release/ROLLBACK.md) before installation.

## Distribution

See the OpenWrt COPYING file and the notices in the individual sources.
Keep the original notices and patch attribution. Review distribution
permission for every externally supplied component independently. Preparing
local inputs or verifying their checksums conveys no redistribution grant.
For a release, retain the matching source revisions, local changes, feed
patches, build configuration and build instructions for the exact release.

Link the matching Suricata source with the release. Retain patches, notices, configuration and build instructions.
Keep the two separately supplied package versions and checksums paired
with the release. The development profile can be built without
the four Suricata packages.
