#!/usr/bin/env python3
"""Prepare a local data-only OpenWrt APK for LN6001 from supplied files.

Use the original MBE70WRT 1.2.0.15 image and both LN6001 entries from
https://github.com/openwrt/firmware_qca-wireless/tree/54a48d9628206d41496a09dc935b56c34dd775ea
The caller supplies unsquashfs and OpenWrt apk-tools v3. Run on Linux.
There are no downloads, key requirements or device operations.

This package stages regional choices only. A separate board-specific startup
service must read the real factory region, select the authorized pair, enforce
country and DFS restrictions, and obtain calibration from the unit. The stock
JP choice is JP for both radios. No radio is enabled by this program.
Review redistribution permission before sharing an APK or firmware containing it.
"""
import argparse
import hashlib
import os
from pathlib import Path
import struct
import subprocess
import tempfile


PACKAGE = "ln6001-stock-board-data"
VERSION = "1.2.0.15-r2"
ROOT = Path("usr/share/ln6001/board-data")
REGIONS = "AH AU CA EU HK JP SG TW US".split()
# The stock selector copies every file in the selected regional directory.
# Do not introduce an override into a SKU which has no such file.
IPQ_DB = {"AU", "HK"}
QCN_DB = {"AH", "AU", "HK", "JP", "SG", "TW"}
IMAGE_HASH = "06b16778253d724e8c299ac0db854b603279bf96ce78fe4c5434605c0b574a92"
SELECTOR_HASH = "770279e4e62ea552db199aed3dae0a6d2eb1a59264221cfac3f842becb026232"
TEMPLATES = {
    "ipq9574": "d13fd71458d47fccc2bcbeb44bceed8b6c91105c29d4b56331bafe0c3849ebee",
    "qcn9274": "79210920b1923eba9e2dc7701f2c983796aec372e7d7c6a929d5c457b816cf60",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def read_stock(image, name):
    return subprocess.check_output([
        "unsquashfs", "-processors", "1", "-o", "18440276", "-cat", image, name
    ])


def fields(data):
    pos = 0
    while pos < len(data):
        check(len(data) - pos >= 8, "Truncated board field")
        tag, size = struct.unpack_from("<II", data, pos)
        pos += 8
        end = pos + size
        pos = (end + 3) & ~3
        check(pos <= len(data), "Invalid board length")
        yield tag, data[end - size:end]


def field(tag, data):
    return struct.pack("<II", tag, len(data)) + data + bytes(-len(data) % 4)


def wrap(template, stock, database, ipq):
    # Use the stock board and every available stock regulatory override.
    # The QCN radio requires a database even for SKUs without a separate one.
    # For those SKUs retain the public radio firmware's default entry.
    records = list(fields(template[20:]))
    check([k for k, _ in records] == ([0] if ipq else [0, 1]),
          "Unexpected public board groups")
    result = bytearray(template[:20])
    for group, contents in records:
        entries = list(fields(contents))
        check([k for k, _ in entries] == [0, 1], "Unexpected board entries")
        name, value = entries[0][1], entries[1][1]
        new = stock if group == 0 else database
        if new is not None:
            check(len(new) == len(value), "Unexpected stock record size")
            value = new
        result.extend(field(group, field(0, name) + field(1, value)))
    if ipq and database is not None:
        check(len(database) == 24278, "Unexpected IPQ regulatory record size")
        # Preinit selects one regional file for this integrated AHB radio.
        result.extend(field(1, field(0, b"bus=ahb") + field(1, database)))
    return bytes(result)


def prepare(image, directory):
    check(image.stat().st_size == 55143584 and sha(image.read_bytes()) == IMAGE_HASH,
          "Expected the verified MBE70WRT 1.2.0.15 stock image")
    selector = read_stock(image, "lib/read_caldata_to_fs.sh")
    check(sha(selector) == SELECTOR_HASH, "Stock region selector differs")
    templates = {}
    for radio, expected in TEMPLATES.items():
        data = (directory / ("board-linksys_ln6001." + radio)).read_bytes()
        check(sha(data) == expected, "Wrong public template for " + radio)
        templates[radio] = data
    result = {}
    for region in REGIONS:
        first = read_stock(image, f"lib/firmware/IPQ9574/{region}/bdwlan.b20")
        second = read_stock(image, f"lib/firmware/qcn9224/{region}/bdwlan.b1006")
        first_db = (read_stock(image, f"lib/firmware/IPQ9574/{region}/regdb.bin")
                    if region in IPQ_DB else None)
        second_db = (read_stock(image, f"lib/firmware/qcn9224/{region}/regdb.bin")
                     if region in QCN_DB else None)
        items = {
            "ath11k-board.bin": first,
            "ath11k-board-2.bin": wrap(templates["ipq9574"], first, first_db, True),
            "ath12k-board-2.bin": wrap(templates["qcn9274"], second, second_db, False),
        }
        items["SHA256SUMS"] = "".join(
            f"{sha(value)}  {name}\n" for name, value in items.items()
        ).encode("ascii")
        for name, value in items.items():
            result[ROOT / region / name] = value
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Local stock image")
    parser.add_argument("templates", type=Path, help="Public ipq-wifi source directory")
    parser.add_argument("--apk", default="apk", help="OpenWrt apk-tools v3 command")
    parser.add_argument("--out", type=Path, default=Path.cwd(), help="Output directory")
    args = parser.parse_args()
    output = args.out / f"{PACKAGE}-{VERSION}.apk"
    check(not output.exists(), "Destination already exists")
    items = prepare(args.image, args.templates)
    with tempfile.TemporaryDirectory(prefix="ln6001-") as temp:
        stage = Path(temp) / "root"
        archive = Path(temp) / "local.apk"
        for name, data in items.items():
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            path.chmod(0o444)
        for path in [stage, *stage.rglob("*")]:
            if path.is_dir():
                path.chmod(0o755)
            os.utime(path, (0, 0))
        # A root-mapped user namespace records correct ownership without sudo.
        prefix = [] if os.geteuid() == 0 else ["unshare", "-Ur"]
        subprocess.run([
            *prefix, args.apk, "--no-network", "mkpkg", "--files", stage,
            "--info", "name:" + PACKAGE, "--info", "version:" + VERSION,
            "--info", "arch:noarch", "--info", "license:NOASSERTION",
            "--info", "description:LN6001 regional Wi-Fi board data for local use",
            "--output", archive
        ], env={**os.environ, "SOURCE_DATE_EPOCH": "0"}, check=True)
        # Inspect this locally generated unsigned package in isolation.
        dest = Path(temp) / "checked"
        dest.mkdir()
        subprocess.run([args.apk, "--no-network", "--allow-untrusted", "extract",
                        "--no-chown", "--destination", dest, archive], check=True)
        paths = list(dest.rglob("*"))
        check(all(not p.is_symlink() and (p.is_dir() or p.is_file()) for p in paths),
              "Unexpected entry type")
        actual = {p.relative_to(dest): p.read_bytes() for p in paths if p.is_file()}
        check(actual == items, "Package verification failed")
        data = archive.read_bytes()
        with output.open("xb") as f:
            f.write(data)
        print(f"{sha(data)}  {output.name}")


if __name__ == "__main__":
    main()
