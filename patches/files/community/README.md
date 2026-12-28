# Building LN6001 Community Firmware 261228

For installation, use the [installation and update guide](release/INSTALL.md).
See the [test results](QUALIFICATION.md) for coverage and limitations.
Both profiles include transparent proxy support. The full profile includes
Suricata IPS 0.2.3.

## Source and local inputs

Start with [OpenWrt dad8b7a](https://github.com/openwrt/openwrt/commit/dad8b7a1014e362f79dc80c8f76438d6b224a28b)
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
and protected management frames. Region, channel selection and DFS
are unchanged. Invalid credentials or incomplete radio setup leave APs
off. A missing or invalid factory administrator password locks the
blank root account. Keep local console recovery available.

Test a built image with `./community/test-firstboot` on a Linux host with
Bubblewrap, QEMU user emulation and Python 3 with the crypt module.

## Profiles and services

The Community release `ikm-san/ln6001-community` at `packages-v1` supplies
Auto-IPoE 26.12.28 and the matching board data. The full profile also uses
the four packages from `ikm-san/openwrt-suricata` at `v0.2.3`.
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

Both profiles include the LuCI tools for Wi-Fi Segments, ad blocking,
dynamic DNS, multiple WANs, UPnP, IPsec and Tailscale. They also include
WireGuard, OpenVPN, ZeroTier and network diagnostics. Configure only
the services you use. Wi-Fi Segments can stage separate guest, IoT
and work networks. Validate isolation with real clients on each network
before relying on it. Mesh is opt-in.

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
./community/test-region
./community/test-clock
python3 -B community/test-wps.py
node community/test-setup.js
node community/test-segments.js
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

### Two-node evaluation

The evaluation uses native Wi-Fi framing on ath12k. Keep the management
LAN and WAN separate. Use an isolated bridge named `br-lab` on a network
named `mesh09`. Allow only the intended peer, keep forwarding to other
networks blocked and use disposable settings on a supervised RAM boot.
Leave all factory channel and DFS protections active.

**Pairing.** Leave prplMesh off for the initial button test. Use one
band at a time. The tested combinations were 2.4 GHz channel 1 at
20 MHz and 5 GHz channel 36 at 80 MHz on factory JP units.

| End | Settings on the isolated network |
| --- | --- |
| AP | WPA2-PSK/AES, `wps_pushbutton=1`, `multi_ap=3`, `multi_ap_profile=1`, `wds=1` and `wds_bridge=br-lab` |
| Station | `mode=sta`, `encryption=wps`, `multi_ap=1`, `wds=1` and no initial key |

The short WPS release event starts AP pairing. A release event after
at least three seconds requests station pairing. Verify that the window
closes, the station transitions to WPA2, the four-address interface is
a bridge member and traffic reaches both endpoints. A station can
receive a profile without forwarding if WDS is omitted. Do not use
WPS on 6 GHz. Physical and Bluetooth onboarding remain separate tests.

**Profile synchronization.** This profile accepts one visible 5 GHz
WPA2-PSK/AES fronthaul in RAM. The controller and agent ran in separate
roles on the paired 5 GHz link. Both used `bridge_iface=br-lab` in
the RAM copy of `beerocks_agent.conf`. Keep the bridge isolated before
starting either service. Check the live interface names on the device.

1. On the controller, set `backhaul_wire_iface=br-lab` and use one
   explicit 5 GHz fronthaul profile. Keep backhaul disabled in that
   profile. Choose fresh test credentials for the profile.
2. On the agent, keep the paired station as a bridge member. Use its
   port as `backhaul_wire_iface` in static wired discovery mode. The
   transport uses the existing link. It does not pair the station.
3. Create a separate AP on the same radio and bridge. Set
   `ln6001_sync=1` only on this AP. Match its `wlanN` name, live BSSID,
   mandatory interface and prplMesh radio mapping. Remove unrelated
   radio mappings for this single-radio trial. Set the agent's local
   `ssid` and `key_passphrase` to the AP's current disposable values.
   Empty values prevent the agent from loading its platform settings.
4. Start the controller and agent, verify the new live SSID and join
   from a test client. Check local and forwarded probes. A repeated
   identical profile should leave the wireless settings and AP intact.

Use no production credentials. This path does not update country,
channel or backhaul credentials. It does not provide general-purpose
mesh onboarding or synchronize all bands. Stop both services and
discard the isolated configuration when finished.

### Multi-link recovery trial

The MLO trial is a separate, manually armed RAM experiment on factory JP
units with prplMesh disabled. The isolated SAE four-address backhaul uses
5 GHz channel 36 and 6 GHz PSC 37, both at 80 MHz. Client APs must already
be running on the matching channels and isolated bridge. This experiment
does not configure credentials, pair devices or replace normal DFS handling.
It is inactive in a normal installation.

For an already armed trial, run `sh /tmp/test-mlo-access` after copying
`community/test-mlo-access` to that path in RAM on the secondary. This
checks whether the live AP service user can recognize the trial and
reject an unrelated channel. Monitor client association time, AP stops,
both active links, local probes and forwarded traffic independently.
Always check retained DFS exclusions after a separate recovery test.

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

Include the matching Suricata source archive, patches,
notices, configuration and build instructions with a full release.
Keep the two separately supplied package versions and checksums paired
with the release. The development profile can be built without
the four Suricata packages.
