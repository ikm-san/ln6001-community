#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Verify local LN6001 images from the build tree, without booting a router."""
import ctypes as c
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import tarfile
import tempfile
import zlib

from verify import base, need, out, single


def shared(name, version):
    lib = c.CDLL(f"lib{name}.so.{version}")
    return lib


fdt = shared("fdt", 1)
fdt.fdt_check_full.argtypes = [c.c_char_p, c.c_size_t]
fdt.fdt_path_offset.argtypes = [c.c_char_p, c.c_char_p]
fdt.fdt_getprop.argtypes = [c.c_char_p, c.c_int, c.c_char_p, c.POINTER(c.c_int)]
fdt.fdt_getprop.restype = c.c_void_p
zstd = shared("zstd", 1)
zstd.ZSTD_findFrameCompressedSize.argtypes = [c.c_char_p, c.c_size_t]
zstd.ZSTD_findFrameCompressedSize.restype = c.c_size_t


def prop(tree, path, name):
    node = fdt.fdt_path_offset(tree, path.encode())
    need(node >= 0, f"Missing FIT node {path}")
    size = c.c_int()
    addr = fdt.fdt_getprop(tree, node, name.encode(), c.byref(size))
    need(addr and size.value >= 0, f"Missing FIT field {path}/{name}")
    return c.string_at(addr, size.value)


def fit(data):
    need(fdt.fdt_check_full(data, len(data)) == 0, "Malformed FIT")
    need(prop(data, "/configurations", "default") == b"config@1\0", "Unexpected FIT default")
    items = {}
    for kind, compression in [("kernel", "gzip"), ("fdt", "none")]:
        name = kind + "-1"
        need(prop(data, "/configurations/config@1", kind) == name.encode()+b"\0", "FIT references")
        node = "/images/" + name
        need(prop(data, node, "arch") == b"arm64\0", "Unexpected architecture")
        need(prop(data, node, "compression") == compression.encode()+b"\0", "Unexpected compression")
        blob = prop(data, node, "data")
        # Verify the two existing U-Boot integrity fields. Source trust is separate.
        for i, (algorithm, value) in enumerate([
                ("crc32", struct.pack(">I", zlib.crc32(blob))),
                ("sha1", hashlib.sha1(blob, usedforsecurity=False).digest())], 1):
            check = f"{node}/hash-{i}"
            need(prop(data, check, "algo") == algorithm.encode()+b"\0", "Unexpected FIT hash")
            need(prop(data, check, "value") == value, f"{name} {algorithm} mismatch")
        items[kind] = blob
    tree = items["fdt"]
    need(fdt.fdt_check_full(tree, len(tree)) == 0, "Malformed device tree")
    need(prop(tree, "/", "compatible").split(b"\0")[0] == b"linksys,ln6001", "Wrong device")
    kernel = gzip.decompress(items["kernel"])
    need(kernel[56:60] == b"ARM\x64", "Expected arm64 kernel")
    return kernel, tree


def ram_archive(kernel):
    # Some packages contain Zstandard data stored verbatim inside the outer
    # frame. Only a second independent frame would be ambiguous.
    magic = bytes.fromhex("28b52ffd")
    payload = None
    pos = 0
    while (start := kernel.find(magic, pos)) >= 0:
        tail = kernel[start:]
        size = zstd.ZSTD_findFrameCompressedSize(tail, len(tail))
        if not 0 < size <= len(tail):
            pos = start + len(magic)
            continue
        need(payload is None, "Unexpected second top-level initramfs frame")
        payload = tail[:size]
        pos = start + size
    need(payload is not None, "Missing initramfs frame")
    data = subprocess.check_output(["zstd", "-dcq"], input=payload)
    cpio = single(base, "build_dir/target-*/linux-*/linux-*/usr/initramfs_data.cpio")
    need(data == cpio.read_bytes(), "RAM image does not match the current archive")
    return data


def local_files(directory):
    items = {}
    for p in directory.rglob("*"):
        mode = p.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        name = p.relative_to(directory).as_posix()
        if stat.S_ISLNK(mode):
            payload = os.fsencode(os.readlink(p))
        else:
            need(stat.S_ISREG(mode), f"Unexpected file type for {name}")
            payload = p.read_bytes()
        items[name] = (mode, hashlib.sha256(payload).digest())
    return items


def compare_files(expected, actual, label):
    for name in sorted(expected.keys() | actual.keys()):
        need(expected.get(name) == actual.get(name), f"{label} file or mode mismatch for {name}")
    print(f"PASS {label} matches all {len(expected)} staged files and links")


def verify_ram(data, expected):
    items = {}
    seen = set()
    pos = 0
    devices = {"dev/" + n for n in ("console", "null", "zero", "tty", "tty0", "tty1", "random", "urandom")}
    while True:
        need(data[pos:pos+6] == b"070701", "Invalid newc header")
        fields = [int(data[k:k+8], 16) for k in range(pos+6, pos+110, 8)]
        mode, size, length = fields[1], fields[6], fields[11]
        pos += 110
        need(0 < length <= 4096 and data[pos+length-1:pos+length] == b"\0", "Invalid newc name")
        name = data[pos:pos+length-1].decode().removeprefix("./")
        pos = (pos+length+3) & ~3
        need(pos+size <= len(data), "Truncated newc file")
        content = data[pos:pos+size]
        pos = (pos+size+3) & ~3
        if name == "TRAILER!!!":
            need(size == 0 and not data[pos:].strip(b"\0"), "Unexpected archive trailer")
            break
        need(name not in seen and not name.startswith("/") and ".." not in Path(name).parts,
             "Invalid or duplicate archive name")
        seen.add(name)
        if stat.S_ISDIR(mode):
            continue
        if name in devices:
            need(stat.S_ISCHR(mode), "Expected character device")
            devices.remove(name)
            continue
        if name == "init":
            need(mode == 0o100755 and content == (base/"target/linux/generic/other-files/init").read_bytes(),
                 "RAM startup differs from source")
            continue
        if stat.S_ISLNK(mode):
            content = content.removesuffix(b"\0")
        items[name] = (mode, hashlib.sha256(content).digest())
    need("init" in seen and not devices, "Incomplete RAM startup files")
    compare_files(expected, items, "RAM")


def verify_factory(data, kernel, root):
    need(fdt.fdt_check_full(data, len(data)) == 0, "Malformed factory FIT")
    need(0 < len(kernel) <= 8 << 20, "Factory kernel size")
    need(root.startswith(b"hsqs") and len(root) <= 128 << 20, "Factory filesystem")
    used = int.from_bytes(root[40:48], "little")
    need(0 < used <= len(root) and (used + 65535) // 65536 * 65536 == len(root),
         "Unexpected SquashFS boundary")
    marker = bytes.fromhex("deadc0de")
    need(not any(root[i:i+4] in (marker, bytes.fromhex("19852003"))
                 for i in range(0, len(root), 65536)), "Early stock overlay marker")
    fdt.fdt_first_subnode.argtypes = [c.c_char_p, c.c_int]
    fdt.fdt_next_subnode.argtypes = [c.c_char_p, c.c_int]
    node = fdt.fdt_first_subnode(data, fdt.fdt_path_offset(data, b"/images"))
    for name, expected in (("hlos", kernel), ("rootfs", root + marker)):
        path = "/images/" + name
        need(node >= 0 and node == fdt.fdt_path_offset(data, path.encode()),
             "Unexpected factory image member")
        need(prop(data, path, "data") == expected, f"Factory {name} mismatch")
        check = path + "/hash@1"
        need(prop(data, check, "algo") == b"crc32\0" and
             prop(data, check, "value") == struct.pack(">I", zlib.crc32(expected)),
             f"Factory {name} checksum")
        node = fdt.fdt_next_subnode(data, node)
    need(node == -1, "Extra factory image section")
    print("PASS factory FIT matches sysupgrade and stock overlay boundary")


def main():
    root = single(base, "build_dir/target-*/root-qualcommbe")
    expected = local_files(root)
    ram = single(out, "*linksys_ln6001*initramfs*.itb")
    upgrade = single(out, "*linksys_ln6001*sysupgrade.bin")
    kernel, dt = fit(ram.read_bytes())
    verify_ram(ram_archive(kernel), expected)
    meta = json.loads(subprocess.check_output([base/"staging_dir/host/bin/fwtool", "-i", "-", upgrade]))
    need(meta["supported_devices"] == ["linksys,ln6001"] and
         meta["version"]["target"] == "qualcommbe/ipq95xx" and
         meta["version"]["board"] == "linksys_ln6001", "Wrong upgrade target")
    prefix = "sysupgrade-linksys_ln6001"
    with tarfile.open(upgrade, "r:") as tar:
        need(sorted(tar.getnames()) == [prefix, prefix+"/CONTROL", prefix+"/kernel", prefix+"/root"],
             "Unexpected upgrade members")
        for item in ("CONTROL", "kernel", "root"):
            need(tar.getmember(prefix+"/"+item).isfile(), "Unexpected tar entry type")
        kernel = tar.extractfile(prefix+"/kernel").read()
        _, tree = fit(kernel)
        factory = single(out, "*linksys_ln6001*factory.bin")
        verify_factory(factory.read_bytes(), kernel, tar.extractfile(prefix+"/root").read())
        need(tree == dt, "Different hardware description in the two images")
        offset = tar.getmember(prefix+"/root").offset_data
    # Check the console entry in the listing. Never create a host device node.
    devices = subprocess.check_output(["unsquashfs", "-lln", "-o", str(offset), upgrade],
                                      text=True).splitlines()
    devices = [line for line in devices if line[:1] in ("b", "c", "p", "s") and "squashfs-root/" in line]
    need(len(devices) == 1 and re.fullmatch(
        r"crw-------\s+0/0\s+5,\s*1\s+.+\s+squashfs-root/dev/console", devices[0]),
        "Unexpected SquashFS device")
    with tempfile.TemporaryDirectory(prefix="ln6001-image-") as folder:
        dest = Path(folder)/"root"
        subprocess.run(["unsquashfs", "-no-progress", "-processors", "2", "-no-xattrs",
                        "-o", str(offset), "-d", dest, "-excludes", upgrade, "dev/console"], check=True, stdout=subprocess.DEVNULL)
        compare_files(expected, local_files(dest), "SquashFS")
    print("PASS both FITs, device identity, matching device trees and sysupgrade metadata")


if __name__ == "__main__":
    main()

