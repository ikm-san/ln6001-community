#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the selected packages without network access or changes to supplied files."""
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
GROUPS = {"apks": "apks.sha256", "suricata": "suricata.sha256"}


def main():
    dev = "CONFIG_LN6001_SURICATA_APKS=y" not in (ROOT / ".config").read_text().splitlines()
    groups = {"apks": GROUPS["apks"]} if dev else GROUPS
    subprocess.run([ROOT / "community/check-apks", *(["--development"] if dev else [])], check=True)
    with tempfile.TemporaryDirectory(prefix="ln6001-inputs-") as folder:
        tmp = Path(folder)
        (tmp / "community").mkdir()
        local = tmp / ".local"
        local.mkdir()
        check = tmp / "community/check-apks"
        shutil.copy(ROOT / "community/check-apks", check)
        for group, pins in groups.items():
            shutil.copy(ROOT / "community" / pins, tmp / "community" / pins)
            shutil.copytree(ROOT / ".local" / group, local / group)
        count = 0

        def validate(ok, *args):
            nonlocal count
            if dev and not args:
                args = ("--development",)
            result = subprocess.run([check, *args], capture_output=True, cwd=tmp)
            if (result.returncode == 0) != ok:
                raise SystemExit(f"Unexpected result in input test {count + 1}")
            count += 1

        validate(True)
        validate(True, "--development")
        validate(False, "--unknown")
        for group, name in groups.items():
            directory = local / group
            pins = tmp / "community" / name
            for extra in ("extra.apk", ".unlisted.apk", "extra.txt"):
                path = directory / extra
                path.touch()
                validate(False)
                path.unlink()
            for f in sorted(directory.glob("*.apk")):
                saved = f.read_bytes()
                f.unlink()
                validate(False)
                f.symlink_to(ROOT / ".local" / group / f.name)
                validate(False)
                f.unlink()
                f.write_bytes(saved + b"x")
                validate(False)
                f.write_bytes(saved)
            directory.rename(tmp / "other")
            validate(False)
            validate(group == "suricata", "--development")
            directory.symlink_to(tmp / "other", target_is_directory=True)
            validate(False)
            directory.unlink()
            (tmp / "other").rename(directory)
            backup = pins.read_bytes()
            pins.write_bytes(backup + backup)
            validate(False)
            pins.write_bytes(backup)
            pins.rename(tmp / "pins")
            pins.symlink_to(tmp / "pins")
            validate(False)
            pins.unlink()
            (tmp / "pins").rename(pins)
            validate(True)
        print(f"Passed {count} offline package checks.")


if __name__ == "__main__":
    main()
