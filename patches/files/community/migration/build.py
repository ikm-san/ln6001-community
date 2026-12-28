#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Wrap the local LN6001 Community build for the earlier Community updater."""
import argparse
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tarfile
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from verify import base, need, out, single

images = runpy.run_path(str(HERE.parent / "verify-images.py"))
prop = images["prop"]


def outer(kernel, root):
    kernel += bytes(-len(kernel) % 512)
    need(0 < len(kernel) <= 8 << 20, "Kernel exceeds slot")
    need(0 < len(root) <= 128 << 20 and len(root) % 65536 == 0, "Root size")
    source = ['/dts-v1/; / { timestamp = <0>; description = "Flashing emmc 200 200"; images {']
    nodes = {}
    for kind, data, suffix in (("hlos", kernel, "fit-uImage.itb.padded"),
                               ("rootfs", root, "squashfs-root.img")):
        Path(kind).write_bytes(data)
        label = "openwrt-qualcommbe-ipq95xx-linksys_ln6001-" + suffix
        tag = hashlib.sha1(label.encode()).hexdigest()
        nodes[f"/images/{kind}-{tag}"] = data
        source.append(f"""
            {kind}-{tag} {{
                description = "{label}";
                type = "firmware";
                arch = "arm";
                compression = "none";
                data = /incbin/("{kind}");
                hash@1 {{ algo = "crc32"; value = <0x{zlib.crc32(data):08x}>; }};
            }};""")
    source.append("}; };")
    result = subprocess.check_output(["dtc", "-q", "-I", "dts", "-O", "dtb"],
                                     input="\n".join(source).encode())
    for node, data in nodes.items():
        need(prop(result, node, "data") == data, "Wrapper payload changed")
        need(prop(result, node + "/hash@1", "value") == zlib.crc32(data).to_bytes(4, "big"),
             "Wrapper checksum")
    return result


def kernel_fit(original, recipe, epoch):
    image, tree = images["fit"](original)
    Path("Image").write_bytes(image)
    Path("device.dtb").write_bytes(tree)
    subprocess.run(["lzma", "e", "Image", "-lc1", "-lp2", "-pb2", "Image.lzma"], check=True)
    # Reuse the normal recipe with local inputs and the legacy compression.
    it = iter(("Image.lzma", "device.dtb"))
    source, count = re.subn(r'incbin/\("[^"]+"', lambda _: 'incbin/("' + next(it) + '"',
                            recipe.read_text())
    need(count == 2 and source.count('"gzip"') == 1, "Unexpected kernel recipe")
    Path("bridge.its").write_text(source.replace('"gzip"', '"lzma"'))
    subprocess.run(["mkimage", "-f", "bridge.its", "bridge.itb"], check=True,
                   env=dict(os.environ, SOURCE_DATE_EPOCH=str(epoch)), stdout=subprocess.DEVNULL)
    fit = Path("bridge.itb").read_bytes()
    need(lzma.decompress(prop(fit, "/images/kernel-1", "data")) == image, "Kernel changed")
    need(prop(fit, "/images/fdt-1", "data") == tree, "Device tree changed")
    return fit


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path)
    args = cli.parse_args()
    dest = args.destination.absolute()
    need(not dest.exists(), "Choose a new destination")
    os.environ["PATH"] = str(base / "staging_dir/host/bin") + ":" + os.environ["PATH"]
    archive = single(out, "*linksys_ln6001*sysupgrade.bin")
    recipe = single(base, "build_dir/target-*/linux-qualcommbe_ipq95xx/linksys_ln6001-uImage.itb.its")
    meta = json.loads(subprocess.check_output(["fwtool", "-i", "-", archive]))
    need(meta["supported_devices"] == ["linksys,ln6001"] and
         meta["version"]["target"] == "qualcommbe/ipq95xx" and
         meta["version"]["board"] == "linksys_ln6001", "Unexpected device")
    with tarfile.open(archive, "r:") as tar:
        prefix = "sysupgrade-linksys_ln6001/"
        kernel = tar.extractfile(prefix + "kernel").read()
        root = tar.extractfile(prefix + "root").read()
    need(root.startswith(b"hsqs"), "SquashFS required")
    epoch = int.from_bytes(root[8:12], "little")
    stamp = int(os.environ.pop("SOURCE_DATE_EPOCH", epoch))
    previous = Path.cwd()
    with tempfile.TemporaryDirectory(dir=dest.parent) as work:
        try:
            os.chdir(work)
            fit = kernel_fit(kernel, recipe, stamp)
            Path("root").write_bytes(root)
            subprocess.run(["fakeroot", HERE / "rootfs", str(epoch)], check=True)
            data = Path("migrated").read_bytes()
            size = int.from_bytes(data[40:48], "little")
            need(data.startswith(b"hsqs") and 0 < size <= len(data) and not any(data[size:]),
                 "Invalid filesystem padding")
            result = outer(fit, data[:size] + bytes(-size % 65536))
            with dest.open("xb") as stream:
                stream.write(result)
        finally:
            os.chdir(previous)


if __name__ == "__main__":
    main()
