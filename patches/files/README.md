# LN6001 OpenWrt Community Firmware 270101

## 日本語

Linksys Velop WRT Pro 7（LN6001 / MBE70WRT）向けの OpenWrt SNAPSHOT（`396cb9911d`、Linux 6.18.71）ベースのファームウェアです。

- **メッシュ**　LN6001-JP では 5 GHz の 160 MHz と 6 GHz の 320 MHz を同時に使えます。LuCI の「ステータス → メッシュ」で各リンクの帯域幅、信号強度、リンク速度を確認できます。帯域幅の変更後に再接続するまでの時間を短縮しました。切り替え時には一時的に通信が途切れます。
- **Wi-Fi の分離**　AI 機器用と IoT 機器用のネットワークを個別に作成できます。どちらも IPv4 でインターネットに接続でき、メイン LAN へのアクセスは遮断されます。ゲスト Wi-Fi はサテライトにも同期できます。
- **Suricata IPS 0.2.4**　検査対象の LAN ゾーンを選択できます。IoT 機器だけを検査するには、LAN インターフェースの個別選択を解除し、LAN ゾーンで `IoT (ln_iot)` だけを選びます。適用後、メイン LAN が検査対象に含まれていないことを確認してください。
- **インターネット LED**　白は IPv4 と IPv6、緑は IPv4 のみ、青は IPv6 のみです。赤はどちらにも接続できないか、最新の状態を取得できないことを示します。

純正ファームウェアからは `factory.bin` を使い、設定を引き継がずにインストールします。Community Firmware 261228、261230、261231 からは `sysupgrade.bin` を使い、設定を保持して更新します。メッシュではサテライトを先に更新し、再接続を確認してから親機を更新してください。

## English

Built for the Linksys Velop WRT Pro 7 (LN6001 / MBE70WRT) on OpenWrt SNAPSHOT `396cb9911d` with Linux 6.18.71.

- **Mesh** on LN6001-JP supports simultaneous 160 MHz on 5 GHz and 320 MHz on 6 GHz. **Status → Mesh** shows width, signal and negotiated link rates. Recovery is faster after width changes, though the change can still interrupt traffic. The 5 GHz link can fall back to 80 MHz if wide operation is unavailable. DFS checks still apply.
- **Network → Wi-Fi Segments** lets you create separate AI and IoT networks. Each has IPv4 internet access and blocks access to the main LAN. Guest Wi-Fi can also sync to a satellite.
- **Suricata IPS 0.2.4** lets you choose which LAN zones to inspect. For IoT-only inspection, clear individual LAN interface selections and choose only `IoT (ln_iot)` under LAN zones. Apply the settings and confirm the main LAN is absent from the active interfaces.
- **Internet LED** shows white for dual stack, green for IPv4 only and blue for IPv6 only. Red means neither family responds or the status is stale.

From stock, install `factory.bin` with **Keep settings** off. From Community Firmware 261228, 261230 or 261231, use `sysupgrade.bin` with **Keep settings** on. Update the satellite first and confirm it reconnects before updating the controller.

[Installation and recovery / インストールと復旧](https://github.com/ikm-san/ln6001-lab) · [Source](https://github.com/ikm-san/ln6001-community/tree/270101) · [Suricata packages and matching source](https://github.com/ikm-san/openwrt-suricata/releases/tag/v0.2.4)

[Build guide](community/README.md) · [Installation](community/release/INSTALL.md) · [Recovery](community/release/ROLLBACK.md)
