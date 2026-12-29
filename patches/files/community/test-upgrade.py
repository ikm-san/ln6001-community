#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise LN6001 upgrade and boot acknowledgement against disposable files."""

import argparse
import gzip
import hashlib
import io
import os
from pathlib import Path
import struct
import subprocess
import tarfile
import tempfile

BASE = Path(__file__).resolve().parents[1]
DEVICE = BASE / "target/linux/qualcommbe/ipq95xx/base-files"
PARTS = {
    3: ("0:BOOTCONFIG", 4130, 512), 4: ("0:BOOTCONFIG1", 4642, 512),
    21: ("u_env", 24098, 512), 22: ("s_env", 24610, 512),
    26: ("0:WIFIFW", 27170, 20480), 27: ("0:WIFIFW_1", 47650, 20480),
    28: ("0:HLOS", 68130, 16384), 29: ("rootfs", 84514, 1024000),
    30: ("0:HLOS_1", 1108514, 16384), 31: ("rootfs_1", 1124898, 1024000),
}
NAMES = ["0:DEVCFG", "0:APDP", "0:RPM", "0:CDT", "0:APPSBL", "0:HLOS", "rootfs", "0:WIFIFW"]
MAGIC = 0x20110811


def record(os_slot, wifi, age=7, root=None):
    entries = bytearray(512)
    struct.pack_into("<III", entries, 0, 0xa3a2a1a0, age, 8)
    flags = [0] * 5 + [os_slot, os_slot if root is None else root, wifi]
    for i, (name, value) in enumerate(zip(NAMES, flags)):
        struct.pack_into("<16sI", entries, 12 + i * 20, name.encode(), value)
    struct.pack_into("<I", entries, 332, 0xb3b2b1b0)
    entries[336:] = b"Z" * 176
    return entries


def counter(n):
    return struct.pack("<III", MAGIC, n, MAGIC + n) + b"K" * 500


def archive(path, kernel, root, control=b"BOARD=linksys_ln6001\n"):
    with tarfile.open(path, "w", format=tarfile.USTAR_FORMAT) as tf:
        for name, data in [("", b""), ("CONTROL", control), ("kernel", kernel), ("root", root)]:
            member = tarfile.TarInfo("sysupgrade-linksys_ln6001/" + name)
            if not name:
                member.type = tarfile.DIRTYPE
            member.size = len(data)
            tf.addfile(member, io.BytesIO(data))


def check(condition, name):
    if not condition:
        raise RuntimeError(name)


def exercise(d, shell, image, stock):
    def part(n):
        return d / f"p{n}"

    def fixture(slot=0, wifi=1, ram=False):
        part(3).write_bytes(record(slot, wifi))
        part(4).write_bytes(record(slot, wifi, age=8))
        part(22).write_bytes(counter(2))
        for n in (26, 27):
            part(n).write_bytes(b"hsqs" + bytes(508))
        for n in range(28, 32):
            part(n).write_bytes(bytes([n]) * 131072)
        (d / "env").write_text(f"{slot+1}\n")
        (d / "cmdline").write_text("\n" if ram else f"root=p{29 + 2*slot}\n")
        (d / "mounts").write_text("tmpfs / tmpfs rw\n" if ram else "overlayfs:/overlay / overlay rw\n")

    def snapshot():
        paths = [part(n) for n in PARTS if n != 21] + [d / "env"]
        return {p.name: hashlib.sha256(p.read_bytes()).digest() for p in paths}

    def adapt(text):
        for old, new in [("/etc/.ln6001-migration/settings.tgz", "pending-import"),
                         ("/dev/mmcblk0p", "p"), ("/sys/class/block", "sys"),
                         ("/proc/cmdline", "cmdline"), ("/proc/mounts", "mounts"),
                         ("/tmp/", "tmp/"), ("/lib/preinit/81_ln6001_region", "community"),
                         (". /lib/upgrade/ln6001.sh", ". ./upgrade")]:
            text = text.replace(old, new)
        check("/dev/mmc" not in text and "of=/dev/" not in text, "unsafe test path")
        return text

    (d / "tmp/sysinfo").mkdir(parents=True)
    (d / "tmp/sysinfo/board_name").write_text("linksys,ln6001\n")
    (d / "community").touch()
    for n, (label, start, size) in PARTS.items():
        sd = d / f"sys/mmcblk0p{n}"
        sd.mkdir(parents=True)
        (sd / "uevent").write_text(f"DEVNAME=mmcblk0p{n}\nPARTNAME={label}\n"
                                   f"PARTUUID=01234567-89ab-cdef-0123-{n:012d}\n")
        for key, val in [("start", start), ("size", size), ("ro", 0)]:
            (sd / key).write_text(f"{val}\n")
    (d / "upgrade").write_text(adapt((DEVICE / "lib/upgrade/ln6001.sh").read_text()))
    (d / "ack").write_text(adapt((DEVICE / "etc/init.d/bootcount").read_text()))
    (d / "setup").write_text("""
. ./upgrade
. ./ack
fw_printenv() {
    case "$2" in
        boot_part) cat env ;;
        boot_part_ready) echo 3 ;;
        auto_recovery) echo yes ;;
        *) return 1 ;;
    esac
}
fw_setenv() {
    [ "$1" = boot_part ] && [ "$fault" != env ] || return 1
    echo "$2" > env
}
board_name() { echo linksys,ln6001; }
ln6001_management_ready() { [ "$fault" != lan ]; }
logger() { :; }
sync() { :; }
sleep() { if [ "$1" = 3600 ]; then exit 91; fi; }
dd() {
    case " $* " in
        *" of=p30 "*) [ "$fault" != payload ] || return 1 ;;
        *" of=p4 "*) [ "$fault" != selector ] || return 1 ;;
    esac
    command dd "$@"
}
""")
    count = 0

    def run(cmd, rc=0, fault="", backup="", readonly=False):
        nonlocal count
        before = snapshot() if readonly else None
        result = subprocess.run(shell + ["-c", ". ./setup\n" + cmd], cwd=d, timeout=90,
                                env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "fault": fault,
                                     "UPGRADE_BACKUP": backup}, text=True, capture_output=True)
        check(result.returncode == rc, f"case {count+1} {cmd} exit {result.returncode} expected {rc}: {result.stderr}")
        if readonly:
            check(snapshot() == before, f"unexpected write in {cmd}")
        count += 1

    kernel = struct.pack(">II", 0xd00dfeed, 128) + bytes(120)
    root = bytearray(65536)
    root[:4] = b"hsqs"
    struct.pack_into("<Q", root, 40, 65200)
    archive(d / "good", kernel, root)
    saved = io.BytesIO()
    with tarfile.open(fileobj=saved, mode="w") as tf:
        content = b"config interface 'lan'\n\toption proto 'static'\n"
        member = tarfile.TarInfo("etc/config/network")
        member.size = len(content)
        tf.addfile(member, io.BytesIO(content))
    settings = gzip.compress(saved.getvalue(), mtime=0)
    (d / "settings").write_bytes(settings)
    for invalid in (b"test-settings", gzip.compress(b"not a tar"), settings[:-10],
                    settings[:3] + b"\x08" + settings[4:]):
        fixture()
        (d / "broken").write_bytes(invalid)
        run("ln6001_do_upgrade good", 1, backup="broken", readonly=True)
    for slot in (0, 1):
        for wifi in (0, 1):
            for ram in (False, True):
                fixture(slot, wifi, ram)
                target = 1 - slot
                inactive = 28 + 2 * target
                run(f'[ "$(ln6001_upgrade_slot)" = {slot} ]', readonly=True)
                run("boot", readonly=ram)
                check(part(22).read_bytes() == counter(2 if ram else 0), "acknowledgement")
                if ram:
                    run("ln6001_active_slot", 1, readonly=True)
                before = snapshot()
                run("ln6001_do_upgrade good", backup="" if ram else "settings")
                after = snapshot()
                changed = {k for k in before if before[k] != after[k]}
                check(changed == {"p3", "p4", f"p{inactive}", f"p{inactive+1}", "env"}, "write set")
                check(part(3).read_bytes() == part(4).read_bytes() == record(target, target, 9), "selectors")
                check((d / "env").read_text().strip() == str(target+1), "environment")
                check(part(inactive).read_bytes()[:len(kernel)] == kernel, "kernel")
                data = part(inactive+1).read_bytes()
                check(data[:len(root)] == root, "rootfs")
                expect = b"" if ram else settings
                check(data[len(root):len(root)+4096] == expect.ljust(4096, b"\0"), "overlay")

    for target in (0, 1):
        fixture(1-target, ram=True)
        n = 28 + target*2
        part(n).write_bytes(kernel)
        part(n+1).write_bytes(root + settings)
        pins = [hashlib.sha256(part(i).read_bytes()).hexdigest() for i in (n,n+1)]
        rollback = f"ln6001_rollback {target+1} {pins[0]} {pins[1]}"
        run(rollback, 1, readonly=True)  # counter already 2
        part(22).write_bytes(counter(1))
        run(rollback + "0", 1, readonly=True)
        (d / "mounts").write_text("overlayfs:/overlay / overlay rw\n")
        run(rollback, 1, readonly=True)
        (d / "mounts").write_text("tmpfs / tmpfs rw\n")
        before = snapshot()
        run(rollback)
        after = snapshot()
        check({k for k in before if before[k] != after[k]} == {"p3","p4","env"}, "rollback writes")
        check(part(3).read_bytes() == part(4).read_bytes() == record(target, target, 9), "rollback")
        check((d / "env").read_text().strip() == str(target+1), "rollback env")
        run(rollback, 1, readonly=True)

    for bad in ("wifi", "wifi-magic", "split-wifi", "split-os", "mismatch", "invalid",
                "overflow", "layout", "env", "cmdline", "double-root", "unknown", "duplicate"):
        fixture()
        if bad == "wifi":
            part(27).write_bytes(b"hsqs" + bytes(507) + b"x")
        if bad == "wifi-magic":
            for n in (26, 27):
                part(n).write_bytes(bytes(512))
        if bad == "split-wifi":
            part(4).write_bytes(record(0, 0))
        if bad == "split-os":
            part(4).write_bytes(record(1, 1))
        if bad == "mismatch":
            part(3).write_bytes(record(0, 1, root=1))
        if bad == "invalid":
            part(3).write_bytes(record(0, 2))
        if bad == "overflow":
            part(3).write_bytes(record(0, 1, age=0xfffffffe))
        if bad == "layout":
            (d / "sys/mmcblk0p22/ro").write_text("1\n")
        if bad == "env":
            (d / "env").write_text("2\n")
        if bad in ("cmdline", "double-root", "unknown"):
            (d / "cmdline").write_text({"cmdline":"root=p31", "double-root":"root=p29 root=p29",
                                        "unknown":"root=unknown"}[bad] + "\n")
        if bad == "duplicate":
            part(3).write_bytes(record(0, 1).replace(b"0:DEVCFG", b"0:WIFIFW"))
        run("ln6001_do_upgrade good", 1, readonly=True)
        run("boot", 1, readonly=True)
        (d / "sys/mmcblk0p22/ro").write_text("0\n")
    fixture()
    (d / "pending-import").touch()
    run("boot", 1, readonly=True)
    (d / "pending-import").unlink()
    run("boot", 1, fault="lan", readonly=True)
    (d / "cmdline").write_text("root=PARTUUID=01234567-89AB-CDEF-0123-000000000029\n")
    run('[ "$(ln6001_active_slot)" = 0 ]', readonly=True)
    part(22).write_bytes(counter(2)[:8] + bytes(504))
    run("boot", 1, readonly=True)
    for k, r, ctl in [(kernel[:-1], root, None), (kernel, root[:-1], None),
                      (kernel, bytes(65536), None), (kernel, root + bytes(65536), None),
                      (kernel, root, b"BOARD=wrong\n")]:
        archive(d / "bad", k, r, ctl or b"BOARD=linksys_ln6001\n")
        run("ln6001_check_image bad", 1, readonly=True)
    for fault in ("payload", "selector", "env"):
        fixture()
        before = snapshot()
        run("ln6001_do_upgrade good", 1 if fault == "payload" else 91, fault=fault)
        after = snapshot()
        preserved = ["p22", "p26", "p27", "p28", "p29", "env"]
        if fault == "payload":
            preserved += ["p3", "p4"]
        if fault == "selector":
            preserved += ["p4"]
        check(all(before[k] == after[k] for k in preserved), fault)
    if image:
        fixture(ram=True)
        (d / "candidate").symlink_to(image.resolve(strict=True))
        run("ln6001_preflight candidate", readonly=True)
        run("ln6001_do_upgrade candidate")
        with tarfile.open(image) as tf:
            for n, name in [(30, "kernel"), (31, "root")]:
                data = tf.extractfile("sysupgrade-linksys_ln6001/" + name).read()
                check(part(n).read_bytes()[:len(data)] == data, name)
        check(part(3).read_bytes() == part(4).read_bytes() == record(1, 1, 9), "candidate selector")
    if stock:
        fixture(slot=1)
        (d / "stock").symlink_to(stock.resolve(strict=True))
        run("ln6001_stock_image stock", readonly=True)
        run("ln6001_preflight stock", 1, readonly=True)  # no region or stock Wi-Fi
        # The fixture has synthetic Wi-Fi partitions. Keep the real image checks.
        ready = "ln6001_stock_ready() { return 0; }\n"
        run(ready + "ln6001_do_upgrade stock", 1, backup="settings", readonly=True)
        altered = bytearray(stock.read_bytes())
        altered[-1] ^= 1
        (d / "altered").write_bytes(altered)
        run(ready + "ln6001_do_upgrade altered", 1, readonly=True)
        before = snapshot()
        run(ready + "ln6001_do_upgrade stock")
        after = snapshot()
        for k in ("p22", "p26", "p27", "p30", "p31"):
            check(before[k] == after[k], k)
        check(part(3).read_bytes() == part(4).read_bytes() == record(0, 0, 9), "stock selector")
        check((d / "env").read_text().strip() == "1", "stock environment")
        with part(29).open("rb") as rootfs:
            rootfs.seek(36700160)
            check(rootfs.read(4) == bytes.fromhex("deadc0de"), "stock overlay marker")
    print(f"PASS {count} A/B checks on disposable files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path)
    parser.add_argument("--stock", type=Path, help="Original LN6001-JP 1.2.0.15 download")
    parser.add_argument("--qemu-root", type=Path)
    args = parser.parse_args()
    shell = ["/bin/sh"]
    if args.qemu_root:
        r = args.qemu_root.resolve(strict=True)
        shell = ["qemu-aarch64", "-L", str(r), str(r / "bin/busybox"), "ash"]
    with tempfile.TemporaryDirectory(prefix="ln6001-check-") as tmp:
        exercise(Path(tmp), shell, args.image, args.stock)
