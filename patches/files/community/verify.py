#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check a single-device LN6001 build locally without contacting a router."""
import base64
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

base = Path(__file__).resolve().parents[1]
out = base / "bin/targets/qualcommbe/ipq95xx"


def need(ok, message):
    if not ok:
        raise SystemExit(message)


def single(where, mask):
    paths = list(where.glob(mask))
    need(len(paths) == 1, f"Expected one {mask} in {where}, found {len(paths)}")
    return paths[0]


def installed(db, field="V"):
    result = {}
    for entry in db.read_text().strip().split("\n\n"):
        data = dict(line.split(":", 1) for line in entry.splitlines() if line.startswith(("P:", field + ":")))
        if "P" in data:
            need(data["P"] not in result, "Duplicate package in installed database")
            result[data["P"]] = data[field]
    return result


def check_suricata_inputs(db, packages):
    # The installed Q1 identity uses the first 20 bytes of the v3 index hash.
    tool = base / "staging_dir/host/bin/apk"
    with tempfile.TemporaryDirectory() as tmp:
        index = Path(tmp) / "packages.adb"
        subprocess.run([tool, "mkndx", "--allow-untrusted", "-o", index, *packages],
                       check=True, stdout=subprocess.DEVNULL)
        metadata = subprocess.check_output([tool, "adbdump", index], text=True)
    identities = installed(db, "C")
    records = re.findall(r"^  - name: (.+)$([\s\S]*?)(?=^  - name: |\Z)", metadata, re.M)
    need(len(records) == len(packages), "Incomplete Suricata package index")
    for name, record in records:
        digest = re.search(r"^    hashes: ([0-9a-f]{40})[0-9a-f]{24}$", record, re.M)
        need(digest and identities.get(name) == "Q1" + base64.b64encode(
            bytes.fromhex(digest[1])).decode(), f"Installed {name} differs from pinned APK")
    print("Verified all four installed Suricata package identities against the pinned APKs.")


def check_views(root):
    for path in (root / "www/luci-static/resources/view").rglob("*.js"):
        need(path.stat().st_mode & 0o004, f"LuCI view is not publicly readable: {path.relative_to(root)}")


def main():
    config = (base / ".config").read_text().splitlines()
    full = "CONFIG_LN6001_SURICATA_APKS=y" in config
    profile = [] if full else ["--development"]
    subprocess.run([base / "community/check-apks", *profile], check=True)
    subprocess.run([sys.executable, "-B", base / "community/verify-feeds.py", *profile], check=True)
    manifest = single(out, "*.manifest")
    versions = dict(line.split(" - ", 1) for line in manifest.read_text().splitlines())
    need(len(versions) == len(manifest.read_text().splitlines()), "Duplicate manifest entry")
    root = single(base, "build_dir/target-*/root-qualcommbe")
    need((root / "etc/openwrt_version").read_text().strip() == (base / "version").read_text().strip(),
         "Installed revision is stale. Run make package/base-files/clean and rebuild.")
    need(versions == installed(root / "lib/apk/db/installed"), "Installed packages differ from manifest")
    required = """ln6001-stock-board-data auto-ipoe ln6001-community
        prplmesh wireguard-tools kmod-vxlan kmod-veth luci-base luci-mod-network luci-mod-system luci-i18n-base-ja uhttpd
        luci-compat luci-lua-runtime luci-lib-base luci-lib-nixio luci-lib-ip
        luci-lib-jsonc liblucihttp-lua ucode-mod-lua
        kmod-ath11k-ahb kmod-ath12k wpad-mbedtls wireless-regdb uboot-envtools
        kmod-fs-f2fs map ds-lite firewall4 kmod-gpio-button-hotplug""".split()
    required += """adblock luci-app-adblock luci-app-ddns luci-app-mwan3 mwan3
        sqm-scripts luci-app-sqm luci-i18n-sqm-ja kmod-sched-cake kmod-ifb tc-tiny
        luci-app-upnp miniupnpd-nftables simple-captive-portal
        luci-app-ln6001-segments luci-i18n-ln6001-segments-ja
        luci-app-ln6001-tools luci-i18n-ln6001-tools-ja
        wireguard-tools kmod-wireguard luci-proto-wireguard openvpn-openssl
        luci-proto-openvpn strongswan-swanctl strongswan-mod-openssl
        luci-app-strongswan-swanctl tailscale luci-app-tailscale-community zerotier
        kmod-nft-queue kmod-nfnetlink-queue kmod-nf-tproxy kmod-nft-tproxy kmod-ipt-tproxy
        iptables-nft iptables-mod-tproxy nftables-json
        ebtables-legacy kmod-ebtables iperf3 ethtool tcpdump""".split()
    security = {"suricata", "suricata-ips", "luci-app-suricata", "luci-i18n-suricata-ja"}
    need(security.intersection(versions) == (security if full else set()),
         "Suricata package set does not match the selected profile")
    if full:
        need(set((base / "community/suricata.config").read_text().splitlines()) <= set(config),
             "Unexpected Suricata build options")
        packages = [base / ".local/suricata" / f"{name}-{versions[name]}.apk"
                    for name in sorted(security)]
        check_suricata_inputs(root / "lib/apk/db/installed", packages)
        for config in ("suricata", "suricata_ips"):
            values = re.findall(r"^\s*option\s+enabled\s+(\S+)", (root / "etc/config" / config).read_text(), re.M)
            need(values == ["'0'"], f"{config} must be opt-in")
    required += """radsecproxy procps-ng procps-ng-pkill dbus
        bluez-daemon bluez-utils bluez-utils-extra bluez-utils-btmon bluetooth-uart
        kmod-bluetooth kmod-hci-uart kmod-sched-act-vlan kmod-sched-core
        kmod-sched-flower kmod-sched-prio libnl200 libnl-cli200 libnl-nf200
        libarchive liblzma libbz2-1.0 libxml2-16 libfdt""".split()
    need(not list((root / "etc/rc.d").glob("S*radsecproxy")),
         "RadSecProxy must wait for local configuration")
    need((root / "etc/init.d/mwan3").is_file() and
         not list((root / "etc/rc.d").glob("S*mwan3")),
         "mwan3 must be installed and disabled by default")
    segments = base / "package/luci-app-ln6001-segments/root"
    for source in segments.rglob("*"):
        if not source.is_file():
            continue
        rel = source.relative_to(segments)
        dest = root / rel
        need(dest.is_file() and not dest.is_symlink() and source.read_bytes() == dest.read_bytes(),
             f"Stale segment file {rel}")
    trust = (root / "etc/config/ln6001_trust").read_text().split()
    need(trust == ["config", "settings", "'main'", "option", "enabled", "'0'",
                   "option", "discovery", "'0'"], "Trusted Devices must start empty and off")
    for service in ("etc/init.d/ln6001-trust", "usr/libexec/ln6001-trust"):
        need((root / service).stat().st_mode & 0o111, f"Not executable {service}")
    need((root / "etc/rc.d/S91ln6001-trust").is_symlink(), "Missing Trusted Devices startup hook")
    need((root / "www/luci-static/resources/view/network/ln6001-trust.js").is_file(),
         "Missing Trusted Devices view")
    sqm = (root / "etc/config/sqm").read_text()
    for option, expected in (("enabled", "0"), ("interface", "eth1"), ("qdisc", "cake"),
                             ("script", "piece_of_cake.qos")):
        values = re.findall(rf"^\s*option\s+{option}\s+'([^']*)'", sqm, re.M)
        need(values == [expected], f"Unexpected SQM example for {option}")
    need((root / "usr/lib/sqm/piece_of_cake.qos").is_file() and
         (root / "etc/uci-defaults/97-ln6001-sqm").is_file() and
         (root / "www/luci-static/resources/view/network/sqm.js").is_file() and
         list((root / "etc/rc.d").glob("S*sqm")),
         "SQM must expose CAKE in LuCI without enabling a queue")
    need((root / "usr/libexec/rpcd/ln6001.community").stat().st_mode & 0o111 and
         (root / "www/luci-static/resources/view/network/ln6001-sqm.js").is_file() and
         (root / "www/luci-static/resources/view/system/ln6001-community.js").is_file(),
         "Community release checker and IPoE presets must be available in LuCI")
    check_views(root)
    adblock = (root / "etc/config/adblock").read_text()
    for option, expected in (("adb_enabled", "0"), ("adb_feed", "hagezi"),
                             ("adb_hag_feed", "wildcard/tif.mini-onlydomains.txt")):
        values = re.findall(rf"^\s*(?:option|list)\s+{option}\s+'([^']*)'", adblock, re.M)
        need(values == [expected], f"Unexpected Adblock default for {option}")
    feeds = json.loads((root / "etc/adblock/adblock.feeds").read_text())
    need(feeds["tofu"]["url"] ==
         "https://raw.githubusercontent.com/tofukko/filter/master/Adblock_Plus_list.txt"
         and not (root / "etc/adblock/adblock.custom.feeds").read_text().strip(),
         "Missing optional TOFU feed or unexpected custom feed override")
    need((root / "etc/uci-defaults/96-ln6001-factory").stat().st_mode & 0o111,
         "Factory setup script must be executable")
    missing = set(required) - versions.keys()
    need(not missing, f"Missing {sorted(missing)}")
    excluded = re.compile(r"ob[-_]?usp|flwrt|(?:^|[-_./])usp(?:$|[-_./])|tr[-_]?369", re.I)
    selected = re.findall(r"^CONFIG_PACKAGE_([^=]+)=[ym]$", (base / ".config").read_text(), re.M)
    for name in set(versions) | set(selected):
        need(not excluded.search(name), f"Unexpected package {name}")
    for file in root.rglob("*"):
        need(not excluded.search(str(file.relative_to(root))), "Unexpected management file")
    for module in ("nf_tproxy_ipv4", "nf_tproxy_ipv6", "nft_tproxy", "xt_TPROXY"):
        files = list((root / "lib/modules").glob(f"*/{module}.ko"))
        need(len(files) == 1 and files[0].is_file() and files[0].stat().st_size,
             f"Missing or ambiguous TPROXY module {module}")
    extension = root / "usr/lib/iptables/libxt_TPROXY.so"
    need(extension.is_file() and not extension.is_symlink() and extension.stat().st_size,
         "Missing TPROXY command extension")
    for location in ("etc/config/firewall", "etc/firewall.user", "etc/nftables.d", "usr/share/nftables.d"):
        paths = root / location
        for file in paths.rglob("*") if paths.is_dir() else [paths]:
            if file.is_file():
                rules = re.sub(r"#.*", "", file.read_text())
                need(not re.search(r"\btproxy\b", rules, re.I), f"Default TPROXY rule in {file.name}")
    mesh = (root / "etc/config/prplmesh").read_text()
    settings = re.findall(r"^\s*option\s+enabled\s+(.+)$", mesh, re.M)
    need(settings == ["'0'"] and not excluded.search(mesh), "Unexpected mesh defaults")
    need("prplmesh.config.enabled" in (root / "etc/init.d/prplmesh").read_text(),
         "Missing mesh startup guard")
    local = base / "package/ln6001-community/files"
    managed = [(p, p.relative_to(local)) for p in local.rglob("*") if p.is_file()]
    wifi = base / "package/network/config/wifi-scripts"
    for layer, name in [("files-ucode", "lib/netifd/wireless/mac80211.sh"),
                        ("files-ucode", "usr/share/ucode/wifi/hostapd.uc"),
                        ("files", "etc/rc.wps/50-wps_sta"), ("files", "lib/wifi/mac80211.uc")]:
        managed.append((wifi / layer / name, Path(name)))
    managed.append((base / "package/network/services/hostapd/files/hostapd.uc",
                    Path("usr/share/hostap/hostapd.uc")))
    managed.append((base / "package/network/services/dnsmasq/files/dnsmasq.init",
                    Path("etc/init.d/dnsmasq")))
    need((root / "usr/bin/setsid").is_file(), "DHCP retry needs setsid")
    for source, rel in managed:
        dest = root / rel
        mode = 0o644 if rel.parts[0] == "www" else source.stat().st_mode & 0o777
        need(dest.is_file() and not dest.is_symlink() and source.read_bytes() == dest.read_bytes()
             and dest.stat().st_mode & 0o777 == mode, f"Stale runtime file {rel}")
    for name in ("auto-ipoe", "ln6001-stock-board-data"):
        need((base / ".local/apks" / f"{name}-{versions[name]}.apk").is_file(),
             f"Unexpected version for {name}")
    for path in ("etc/init.d/bootcount", "lib/upgrade/ln6001.sh", "etc/rc.button/wps",
                 "etc/rc.button/reset", "www/cgi-bin/luci", "lib/preinit/81_ln6001_region",
                 "usr/sbin/ln6001-internet", "etc/init.d/ln6001-internet",
                 "usr/lib/ucode/lua.so", "usr/lib/lua/luci/dispatcher.lua",
                 "usr/lib/lua/luci/model/uci.lua",
                 "usr/share/rpcd/acl.d/ln6001-community.json",
                 "www/luci-static/resources/view/status/include/05_ln6001.js"):
        need((root / path).is_file(), f"Missing {path}")
    need("channel = 'auto';" in (root / "lib/wifi/mac80211.uc").read_text(),
         "Missing 6 GHz Auto default")
    psc = "acs_exclude_6ghz_non_psc"
    need(psc in (root / "usr/share/ucode/wifi/hostapd.uc").read_text() and
         psc.encode() in (root / "usr/sbin/wpad").read_bytes(),
         "Missing PSC support in Wi-Fi scripts or hostapd")
    device = base / "target/linux/qualcommbe/ipq95xx/base-files"
    for name in ("etc/init.d/bootcount", "lib/upgrade/ln6001.sh", "lib/upgrade/platform.sh"):
        need((device / name).read_bytes() == (root / name).read_bytes(),
             f"Stale boot or upgrade script {name}")
    need((root / "etc/rc.d/S99bootcount").resolve() == (root / "etc/init.d/bootcount").resolve(),
         "Missing boot acknowledgement hook")
    release = (root / "usr/lib/os-release").read_text()
    epochs = re.findall(r'^OPENWRT_BUILD_DATE="([1-9][0-9]{9})"$', release, re.M)
    need(len(epochs) == 1, "Missing or ambiguous firmware build date")
    clock = root / "etc/rc.d/S01ln6001-clock"
    need(clock.is_symlink() and clock.resolve() == (root / "etc/init.d/ln6001-clock").resolve(),
         "Missing early clock startup link")
    need(clock.stat().st_mode & 0o111, "Clock startup script is not executable")
    for name in ("bootcount", "ln6001-internet", "sysntpd"):
        single(root / "etc/rc.d", f"S[0-9][0-9]{name}")
    sets = root / "usr/share/ln6001/board-data"
    pins = sets.parent / "board-sets.sha256"
    regions = "AH AU CA EU HK JP SG TW US".split()
    need(sorted(p.name for p in sets.iterdir()) == regions, "Unexpected regional directory")
    need(len(pins.read_text().splitlines()) == 9, "Expected nine regional manifest pins")
    subprocess.run(["sha256sum", "--check", "--strict", "--status", pins], cwd=sets, check=True)
    for region in regions:
        folder = root / "usr/share/ln6001/board-data" / region
        need(not folder.is_symlink() and all(p.is_file() and not p.is_symlink()
                                              for p in folder.iterdir()), "Bad regional entry")
        subprocess.run(["sha256sum", "--check", "--strict", "--status", "SHA256SUMS"],
                       cwd=folder, check=True)
    for radio, model, filename in [("ath11k", "IPQ9574/hw1.0", "board.bin"),
                                  ("ath11k", "IPQ9574/hw1.0", "board-2.bin"),
                                  ("ath12k", "QCN9274/hw2.0", "board-2.bin")]:
        link = root / "lib/firmware" / radio / model / filename
        need(str(link.readlink()) == f"/tmp/ln6001-radio/boards/{radio}-{filename}",
             f"Unexpected board-data path for {radio}")
    need("LN6001 regulatory configuration rejected" in (root / "lib/netifd/wireless/mac80211.sh").read_text(),
         "Missing country enforcement")
    need((root / "www/cgi-bin/luci").stat().st_mode & 0o111, "LuCI CGI not executable")
    for pattern in ("*linksys_ln6001*factory.bin", "*linksys_ln6001*sysupgrade.bin", "*linksys_ln6001*initramfs*.itb"):
        path = single(out, pattern)
        need(path.stat().st_size > 1024 * 1024, f"Unexpected size for {path.name}")
        expected = hashlib.sha256(path.read_bytes()).hexdigest()
        lines = (out / "sha256sums").read_text().splitlines()
        need(any(line.startswith(expected) and line.split()[-1].lstrip("*./") == path.name
                 for line in lines), "Image digest mismatch")
    print(f"Verified {len(versions)} installed packages, regional records and image checksums.")
    print(f"Verified {len(managed)} runtime files and opt-in mesh defaults. Hardware checks are separate.")


if __name__ == "__main__":
    main()
