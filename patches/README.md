# LN6001 patch series

The base is [OpenWrt dad8b7a101](https://github.com/openwrt/openwrt/commit/dad8b7a1014e362f79dc80c8f76438d6b224a28b).
The repository retains the existing omission of upstream GitHub automation
and editor settings. Its top-level README describes this workflow and
`.gitignore` excludes the local build directory.

[series](series) lists every Community patch, in order. Each patch file
lives directly in this directory. OpenWrt's pre-existing patches stay in
the upstream tree.

| Operation | Purpose |
| --- | --- |
| `apply` | Edit the pinned source once per file. The six groups cover build rules, board setup, upgrades, drivers, Wi-Fi services and MAP-E. |
| `copy` | Place an intact patch where the kernel, wireless or feed build expects it. |
| `replace` | Supply the complete replacement for one upstream PPE patch. |

[files/](files/) mirrors new paths, including [Community scripts](files/community/),
[board services](files/package/ln6001-community/) and [LuCI segments](files/package/luci-app-ln6001-segments/).
These files are copied without replacing existing source. The generated
README and version files belong to the firmware source distribution.

## Patch numbering

Use five digits followed by a descriptive name. Keep filenames and
[series](series) in ascending order. Leave gaps for new entries.

| Range | Layer | Current patches |
| --- | --- | --- |
| 1xxxx | SDK and device support | 10010 build, 10020 board, 10030 images and upgrade |
| 2xxxx | Drivers and wireless stack | 20040 wireless packaging, 20327 Ethernet, 20400 ath12k, 20611 cfg80211, 20957 ath11k |
| 3xxxx | Packages and feeds | 30010 feeds, 30020 prplMesh, 30050 Wi-Fi and hostapd, 30060 MAP-E |

For native patches, use the original number in the last four digits
when available. Keep the exact destination filename in the series even
if a number collides. For open PRs use `NNNNN-scope-name-PRnumber.patch`.

- `ln6001` identifies changes specific to this device.
- `general` identifies fixes applicable to other devices too.
- `mixed` keeps overlapping changes in one patch. Record each PR's scope
  and original patch number separately in the index and series comments.

For new upstream imports, retain the repository, PR number, exact title
and URL. When multiple projects use the same PR number, include the
repository name in the filename. Keep the native destination and upstream
authorship intact. Recheck each change when updating the OpenWrt base.

| Community file number | Upstream patch number | PR scope |
| --- | --- | --- |
| 10020, 10030, 20040 | Direct edits | LN6001 #25449 and factory support #28008 (10030 only) |
| 20400 | 400 | LN6001 #25449, platform MAC support |
| 20400 | 111 | General #27875, 6 GHz TX power |
| 20611 | 611 | General #27943, DFS state |

## Open pull requests for OpenWrt

Checked 2026-12-28. The PR numbers in the filenames identify matching changes. Each reference covers only the scope shown. Review the remaining changes before removing any patch.

| Patch | Pull request | Scope |
| --- | --- | --- |
| [`10020-ln6001-board-PR25449.patch`](10020-ln6001-board-PR25449.patch) | [LN6001 #25449 qualcommbe: add Wi-Fi support for Linksys Velop WRT Pro 7 (LN6001/MBE70)](https://github.com/openwrt/openwrt/pull/25449) | Device tree, network setup and calibration |
| [`10030-ln6001-images-and-upgrade-PR25449-PR28008.patch`](10030-ln6001-images-and-upgrade-PR25449-PR28008.patch) | [LN6001 #25449 qualcommbe: add Wi-Fi support for Linksys Velop WRT Pro 7 (LN6001/MBE70)](https://github.com/openwrt/openwrt/pull/25449) | Radio package selection |
| [`10030-ln6001-images-and-upgrade-PR25449-PR28008.patch`](10030-ln6001-images-and-upgrade-PR25449-PR28008.patch) | [LN6001 #28008 qualcommbe: add factory image support for Linksys LN6001](https://github.com/openwrt/openwrt/pull/28008) | Factory image recipe only. Community A/B recovery is separate |
| [`20040-ln6001-wireless-drivers-PR25449.patch`](20040-ln6001-wireless-drivers-PR25449.patch) | [LN6001 #25449 qualcommbe: add Wi-Fi support for Linksys Velop WRT Pro 7 (LN6001/MBE70)](https://github.com/openwrt/openwrt/pull/25449) | LN6001 Wi-Fi package registration |
| [`20400-mixed-ath12k-PR25449-PR27875.patch`](20400-mixed-ath12k-PR25449-PR27875.patch) | [LN6001 #25449 qualcommbe: add Wi-Fi support for Linksys Velop WRT Pro 7 (LN6001/MBE70)](https://github.com/openwrt/openwrt/pull/25449) | Platform MAC addresses for multiple radios |
| [`20400-mixed-ath12k-PR25449-PR27875.patch`](20400-mixed-ath12k-PR25449-PR27875.patch) | [General #27875 mac80211: ath12k: fix 6 GHz TX power on vdev restart](https://github.com/openwrt/openwrt/pull/27875) | 6 GHz transmit power on restart |
| [`20611-general-cfg80211-dfs-PR27943.patch`](20611-general-cfg80211-dfs-PR27943.patch) | [General #27943 mac80211: preserve DFS state on regulatory domain reapplication](https://github.com/openwrt/openwrt/pull/27943) | DFS state on domain reapplication. Community radar handling is separate |

The ath12k MAC changes also build on [General #23786 wifi: set per-radio MAC address from DT](https://github.com/openwrt/openwrt/pull/23786). That earlier work is credited separately from the LN6001 submission.

## Working with the tree

Run `./patches/prepare` at the repository root. It checks the base,
assembles a temporary tree and places the verified result
at `.local/openwrt`. The generated tree has an empty local Git directory
so feed checks resolve paths relative to OpenWrt. It has no remotes or
commits. Existing build directories are preserved. Reuse
that directory for repeated make commands. To regenerate, move the
old generated directory aside first and preserve any local work.

Run `./patches/prepare --check` to compare a temporary reconstruction
with the 261228 reference, even when a build already exists. The fingerprints
cover relative paths, file contents, executable flags and symlink targets.
The check does not download packages, compile or change an existing build.

## Maintenance

Edit the owning patch against the original upstream file. Keep one owner
per path. Add new files under `files/` and keep every native patch intact.
Make persistent changes here, since edits inside the generated tree will
not carry into a new build. Review the base fingerprint on an upstream
rebase and record a new candidate fingerprint only after qualification.
