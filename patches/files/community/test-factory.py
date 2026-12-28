#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise factory validation on the current Community build in memory."""
from pathlib import Path
import runpy
import tarfile

from verify import need, out, single

verify = runpy.run_path(str(Path(__file__).with_name("verify-images.py")))["verify_factory"]


def reject(data, kernel, root, reason):
    try:
        verify(data, kernel, root)
    except SystemExit as error:
        need(str(error) == reason, f"Unexpected rejection: {error}")
        return
    raise SystemExit(f"Accepted invalid input: {reason}")


def main():
    data = single(out, "*linksys_ln6001*factory.bin").read_bytes()
    with tarfile.open(single(out, "*linksys_ln6001*sysupgrade.bin"), "r:") as archive:
        kernel = archive.extractfile("sysupgrade-linksys_ln6001/kernel").read()
        root = archive.extractfile("sysupgrade-linksys_ln6001/root").read()
    verify(data, kernel, root)
    reject(data[:-1], kernel, root, "Malformed factory FIT")
    reject(data, kernel[:-1], root, "Factory hlos mismatch")
    start = data.index(root)
    for offset in (start, start + len(root)):
        broken = data[:offset] + bytes([data[offset] ^ 1]) + data[offset + 1:]
        reject(broken, kernel, root, "Factory rootfs mismatch")
    early = root[:65536] + bytes.fromhex("deadc0de") + root[65540:]
    reject(data, kernel, early, "Early stock overlay marker")
    print("PASS five invalid factory cases")


if __name__ == "__main__":
    main()
