# LN6001 OpenWrt Community Firmware 270102

## 日本語

Linksys Velop WRT Pro 7（LN6001 / MBE70WRT）向けの OpenWrt SNAPSHOT（`396cb9911d`、Linux 6.18.71）ベースのファームウェアです。

- ネットワークの分離　AI 機器用と IoT 機器用のネットワークを Wi-Fi と有線 LAN の両方で使えます。親機と子機で、それぞれ LAN1 と LAN3 の接続先を選べます。プロバイダーから /56 などのプレフィックスが割り当てられれば、どちらのネットワークでも IPv6 を使えます。/64 が 1 つだけの場合、メイン LAN で IPv6 を使い、AI と IoT は IPv4 でインターネットに接続します。
- 信頼する端末　親機の「ネットワーク」→「信頼する端末」で、メイン LAN のスマートフォンやパソコンと、操作したい IoT 機器を組み合わせます。通信を開始できるのはメイン LAN 側だけです。AirPlay や HomeKit の対応機器を探すには「スマートホーム機器の検出」も有効にします。「通信を許可する」と「スマートホーム機器の検出」は初期設定ではどちらも無効です。AI 機器は対象外です。
- メッシュ　LN6001-JP では 5 GHz 帯の 160 MHz と 6 GHz 帯の 320 MHz を同時に使えます。チャンネル幅の自動調整は初期設定では無効です。
- Suricata IPS 0.2.5　検査する LAN ゾーンを選んだ場合、回線の接続後に WAN ゾーンに加わるトンネルも検査対象に含めます。
- LuCI　「ネットワーク」に IPoE 向け SQM プリセットを追加しました。「システム」→「コミュニティファームウェア」で更新の確認と診断レポートの保存ができます。

Linksys のストックファームウェアからは `factory.bin` を使い、設定を引き継がずにインストールします。Community Firmware からは `sysupgrade.bin` を使い、設定を保持して更新します。メッシュでは子機を先に更新し、再接続を確認してから親機を更新してください。

## English

Built for the Linksys Velop WRT Pro 7 (LN6001 / MBE70WRT) on OpenWrt SNAPSHOT `396cb9911d` with Linux 6.18.71.

- **Network → Network segments** now covers Wi-Fi and Ethernet. Assign LAN1 and LAN3 on each node to the AI or IoT network. Both networks can use IPv6 when the provider delegates enough space. With a single /64, the main LAN keeps IPv6 and AI and IoT use IPv4 for internet access.
- **Network → Trusted Devices** lets a selected main LAN phone or computer start TCP and UDP connections to a paired IoT device. The device can reply. Smart Home Discovery forwards selected AirPlay and HomeKit queries for these pairs. Both controls default to off. AI stays isolated.
- **Mesh** on LN6001-JP can use 160 MHz on 5 GHz and 320 MHz on 6 GHz simultaneously. Automatic width adjustment is off by default.
- **Suricata IPS 0.2.5** includes active tunnels that join the WAN zone after startup when you select LAN zones for inspection.
- **LuCI** adds Network → IPoE SQM presets and System → Community Firmware for checking releases and saving a diagnostic report.

From stock, install `factory.bin` with **Keep settings** off. From Community Firmware, use `sysupgrade.bin` with **Keep settings** on. Update the satellite first and confirm it reconnects before updating the main router.

[Installation and recovery / インストールと復旧](https://github.com/ikm-san/ln6001-lab) · [Source](https://github.com/ikm-san/ln6001-community/tree/270102) · [Suricata packages and matching source](https://github.com/ikm-san/openwrt-suricata/releases/tag/v0.2.5)
