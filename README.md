# LN6001 OpenWrt Community Firmware

**Version 261230** is the latest independent Community build for the Linksys Velop WRT Pro 7 (LN6001 / MBE70WRT), based on OpenWrt SNAPSHOT (`30e256f721`).

## Installation and updates

Use **System → Backup / Flash Firmware** in LuCI.

| Starting point | Image | Keep settings |
| --- | --- | --- |
| First installation from stock Linksys firmware | `-factory.bin` | Off |
| Community Firmware 261228 to a later release | The new release’s `-sysupgrade.bin` | On |

To return to stock on LN6001-JP, use the [original Linksys 1.2.0.15 image](https://support.linksys.com/kb/article/6274-jp/)
in LuCI on 261230. This clears Community settings.

Multi-WAN (mwan3) is installed and disabled by default. Check its startup
setting after upgrading if you use multiple WANs. On LN6001-JP, you can pair two routers
over Bluetooth. A new satellite listens for five minutes on first boot.
Briefly press WPS on the main router only. See the
[pairing guide](patches/files/community/README.md#pairing-two-ln6001-routers).

See [ln6001-lab](https://github.com/ikm-san/ln6001-lab) for downloads and
instructions in Japanese and English.

Read the [installation guide](patches/files/community/release/INSTALL.md) and
[recovery guide](patches/files/community/release/ROLLBACK.md) first.
See the [release notes](patches/files/community/release/RELEASE-NOTES.md) for features and limitations.

## Build

All LN6001 changes live in [patches/](patches/README.md). Start from a
clean Linux checkout with Git, Python 3.11 or newer and the usual
[OpenWrt prerequisites](https://openwrt.org/docs/guide-developer/toolchain/install-buildsystem).
Prepare the source once, then run the normal OpenWrt build in the generated
directory. Running make in the repository root builds the unmodified base.

```sh
./patches/prepare
cd .local/openwrt
./community/download-apks
./community/configure
make -j4 world
python3 -B community/verify.py
python3 -B community/verify-images.py
```

The download step uses the two package releases linked in the build guide. To use verified local inputs instead, substitute
`./community/download-apks --from-dir /path/to/packages`. Keep APKs and
credentials outside the tracked source. The [build guide](patches/files/community/README.md)
describes the two profiles. Its commands run inside the generated tree.

[Patch series](patches/series) · [Test results](patches/files/community/QUALIFICATION.md)
· [OpenWrt documentation](https://openwrt.org/docs/start) · [OpenWrt license](COPYING)
