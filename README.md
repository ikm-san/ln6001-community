# LN6001 OpenWrt Community Firmware 270102

## 日本語

Linksys Velop WRT Pro 7（LN6001 / MBE70WRT）向けの OpenWrt SNAPSHOT（`396cb9911d`、Linux 6.18.71）ベースのファームウェアです。

- **ネットワークの分離**　AI 機器用と IoT 機器用のネットワークを Wi-Fi と有線 LAN の両方で使えます。親機と子機で、それぞれ LAN1 と LAN3 の接続先を選べます。プロバイダーから /56 などのプレフィックスが割り当てられれば、どちらのネットワークでも IPv6 を使えます。/64 が 1 つだけの場合、メイン LAN で IPv6 を使い、AI と IoT は IPv4 でインターネットに接続します。
- **信頼する端末**　親機の「ネットワーク」→「信頼する端末」で、メイン LAN のスマートフォンやパソコンと、操作したい IoT 機器を組み合わせます。通信を開始できるのはメイン LAN 側だけです。AirPlay や HomeKit の対応機器を探すには「スマートホーム機器の検出」も有効にします。「通信を許可する」と「スマートホーム機器の検出」は初期設定ではどちらも無効です。AI 機器は対象外です。
- **メッシュ**　LN6001-JP では 5 GHz 帯の 160 MHz と 6 GHz 帯の 320 MHz を同時に使えます。チャンネル幅の自動調整は初期設定では無効です。
- **Suricata IPS 0.2.5**　検査する LAN ゾーンを選んだ場合、回線の接続後に WAN ゾーンに加わるトンネルも検査対象に含めます。
- **LuCI**　「ネットワーク」に IPoE 向け SQM プリセットを追加しました。「システム」→「コミュニティファームウェア」で更新の確認と診断レポートの保存ができます。

Linksys のストックファームウェアからは `factory.bin` を使い、設定を引き継がずにインストールします。Community Firmware からは `sysupgrade.bin` を使い、設定を保持して更新します。メッシュでは子機を先に更新し、再接続を確認してから親機を更新してください。

## English

Built for the Linksys Velop WRT Pro 7 (LN6001 / MBE70WRT) on OpenWrt SNAPSHOT `396cb9911d` with Linux 6.18.71.

- **Network → Network segments** now covers Wi-Fi and Ethernet. Assign LAN1 and LAN3 on each node to the AI or IoT network. Both networks can use IPv6 when the provider delegates enough space. With a single /64, the main LAN keeps IPv6 and AI and IoT use IPv4 for internet access.
- **Network → Trusted Devices** lets a selected main LAN phone or computer start TCP and UDP connections to a paired IoT device. The device can reply. Smart Home Discovery forwards selected AirPlay and HomeKit queries for these pairs. Both controls default to off. AI stays isolated.
- **Mesh** on LN6001-JP can use 160 MHz on 5 GHz and 320 MHz on 6 GHz simultaneously. Automatic width adjustment is off by default.
- **Suricata IPS 0.2.5** includes active tunnels that join the WAN zone after startup when you select LAN zones for inspection.
- **LuCI** adds Network → IPoE SQM presets and System → Community Firmware for checking releases and saving a diagnostic report.

## Installation and updates

Use **System → Backup / Flash Firmware** in LuCI.

| Starting point | Image | Keep settings |
| --- | --- | --- |
| First installation from stock Linksys firmware | `-factory.bin` | Off |
| Community Firmware 261228, 261230, 261231 or 270101 | The new release’s `-sysupgrade.bin` | On |

To return to stock on LN6001-JP, use the [original Linksys 1.2.0.15 image](https://support.linksys.com/kb/article/6274-jp/)
in LuCI on 261230 or later. This clears Community settings.

For a paired system, unplug LAN1 and LAN3 on the satellite before updating.
Use LAN2 to update the satellite first, then update the main router once the
satellite reconnects. Keep settings on both routers.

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
