#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independently check the image against the stock records and OpenWrt templates."""
import argparse
import hashlib
from pathlib import Path
import struct
import subprocess
import tarfile

from verify import base, need, out, single

STOCK = "06b16778253d724e8c299ac0db854b603279bf96ce78fe4c5434605c0b574a92"
SELECTOR = "770279e4e62ea552db199aed3dae0a6d2eb1a59264221cfac3f842becb026232"
PUBLIC = "9b73577cfd309e056a0f1177e595ca92a40781459726a06f8856d4411c9322dc"
REGIONS = "AH AU CA EU HK JP SG TW US".split()
RADIOS = [
    ("ath11k", "ipq9574", "IPQ9574", "bdwlan.b20"),
    ("ath12k", "qcn9274", "qcn9224", "bdwlan.b1006"),
]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(image, offset, path):
    return subprocess.check_output(["unsquashfs", "-processors", "1", "-o",
                                    str(offset), "-cat", image, path])


def spans(data, pos, limit):
    while pos < limit:
        need(limit - pos >= 8, "Truncated board record")
        tag, size = struct.unpack_from("<II", data, pos)
        start = pos + 8
        end = start + size
        pos = (end + 3) & ~3
        need(pos <= limit, "Invalid board record length")
        yield tag, start, end


def unpack(data):
    # Decode the driver's TLVs without using the package generator.
    need(data[:16] in
         (b"QCA-ATH11K-BOARD", b"QCA-ATH12K-BOARD"), "Invalid file header")
    result = {}
    for group, first, last in spans(data, 20, len(data)):
        fields = list(spans(data, first, last))
        need([f[0] for f in fields] == [0, 1], "Unexpected field order")
        need(group in (0, 1) and group not in result, "Unexpected or duplicate group")
        values = []
        for _, start, end in fields:
            need(not any(data[end:end + (-end) % 4]), "Nonzero field padding")
            values.append(data[start:end])
        result[group] = tuple(values)
    need(0 in result, "Missing board record")
    return result


def template(archive, radio):
    prefix = archive.name.removesuffix(".tar.zst")
    name = f"{prefix}/board-linksys_ln6001.{radio}"
    data = subprocess.check_output(["tar", "-xOf", archive, name])
    reference = bytearray(data)
    for _, first, last in spans(data, 20, len(data)):
        for _, _, end in spans(data, first, last):
            pad = (-end) % 4
            reference[end:end + pad] = bytes(pad)
    return data[:20], unpack(reference)


def stock_files(stock):
    names = subprocess.check_output(["unsquashfs", "-processors", "1", "-o", "18440276",
                                     "-ls", stock, "lib/firmware"], text=True)
    result = set()
    for line in names.splitlines():
        parts = line.removeprefix("squashfs-root/lib/firmware/").split("/")
        if len(parts) >= 3 and parts[0] in ("IPQ9574", "qcn9224") and len(parts[1]) == 2:
            need(len(parts) == 3 and parts[1] in REGIONS, "Unreviewed regional path")
            result.add(tuple(parts))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path, help="Stock MBE70WRT 1.2.0.15 image")
    parser.add_argument("--package-root", type=Path, help="Check an extracted APK before building")
    args = parser.parse_args()
    stock = args.stock.resolve(strict=True)
    need(sha(stock.read_bytes()) == STOCK, "Unexpected stock release")
    need(sha(read(stock, 18440276, "lib/read_caldata_to_fs.sh")) == SELECTOR,
         "Unexpected stock region selector")
    archive = base / "dl/ipq-wifi-2026.12.12~54a48d96.tar.zst"
    need(sha(archive.read_bytes()) == PUBLIC, "Unexpected OpenWrt template archive")
    if args.package_root:
        def get(path):
            src = args.package_root / path
            need(src.is_file() and not src.is_symlink(), f"Missing regular file {path}")
            return src.read_bytes()
    else:
        image = single(out, "*linksys_ln6001*sysupgrade.bin")
        with tarfile.open(image) as tar:
            member = tar.getmember("sysupgrade-linksys_ln6001/root")
            need(member.isfile(), "Missing root filesystem")
            offset = member.offset_data

        def get(path):
            return read(image, offset, path)

    reference = {radio: template(archive, radio) for _, radio, _, _ in RADIOS}
    remaining = stock_files(stock)
    need(len(remaining) == 26, "Stock inventory changed")
    overrides, defaults, identical = set(), set(), 0
    index = []
    for region in REGIONS:
        path = f"usr/share/ln6001/board-data/{region}/"
        expected = {}
        for driver, radio, model, filename in RADIOS:
            original = read(stock, 18440276, f"lib/firmware/{model}/{region}/{filename}")
            remaining.remove((model, region, filename))
            magic, ref = reference[radio]
            name = f"{driver}-board-2.bin"
            actual = get(path + name)
            need(actual[:20] == magic, f"Wrong container for {radio}")
            data = unpack(actual)
            need(data[0] == (ref[0][0], original), f"Board changed for {radio} {region}")
            identical += ref[0][1] == original
            expected[name] = actual
            if driver == "ath11k":
                need(get(path + "ath11k-board.bin") == original, f"Raw board mismatch for {region}")
                expected["ath11k-board.bin"] = original
            if (model, region, "regdb.bin") in remaining:
                db = read(stock, 18440276, f"lib/firmware/{model}/{region}/regdb.bin")
                key = b"bus=ahb" if driver == "ath11k" else ref[1][0]
                need(data.get(1) == (key, db), f"Wrong regulatory record for {radio} {region}")
                remaining.remove((model, region, "regdb.bin"))
                overrides.add((model, region))
            else:
                need(data.get(1) == ref.get(1), f"Unexpected regulatory record for {radio} {region}")
                if 1 in data:
                    defaults.add(region)
        manifest = get(path + "SHA256SUMS")
        need(sorted(manifest.decode("ascii").splitlines()) ==
             sorted(f"{sha(v)}  {k}" for k, v in expected.items()),
             f"Unexpected board manifest in {region}")
        index.append(f"{sha(manifest)}  {region}/SHA256SUMS\n")
    need(not remaining, "Unchecked stock inputs")
    need(len(overrides) == 8 and ("qcn9224", "JP") in overrides, "Unexpected database inventory")
    need(defaults == {"CA", "EU", "US"}, "Unexpected public regulatory defaults")
    need(identical == 0, "Unexpected match with a public board payload")
    joined = "".join(index).encode("ascii")
    pins = "usr/share/ln6001/board-sets.sha256"
    need((base / "package/ln6001-community/files" / pins).read_bytes() == joined,
         "Regional manifests differ from the independently pinned sets")
    if not args.package_root:
        need(get(pins) == joined, "Wrong installed regional index")
    print("Verified 18 stock boards, 9 raw copies, 8 stock databases and all 9 manifest pins.")
    print("CA, EU and US retain the public QCN regulatory default. No stock override is present.")


if __name__ == "__main__":
    main()
