#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the first-boot quarantine without touching live system paths."""
import gzip
from pathlib import Path
import subprocess
import tempfile


def exercise(case):
    source = Path(__file__).with_name("79_ln6001_migration").read_text()
    with tempfile.TemporaryDirectory() as folder:
        d = Path(folder)
        (d / "board").write_text("linksys,ln6001\n")
        shadow = d / "shadow"
        shadow.write_text("root::1:2:3:4:5:6:7\n")
        backup, plain = d / "backup", d / "plain"
        held = d / "pending/settings.tgz"
        if case in ("compressed", "both", "broken"):
            backup.write_bytes(b"broken" if case == "broken" else gzip.compress(b"valid"))
        if case in ("tar", "both"):
            plain.write_bytes(b"valid")
        for old, new in (("/sysupgrade.tgz", backup), ("/tmp/sysupgrade.tar", plain),
                         ("/etc/.ln6001-migration", held.parent), ("/tmp/sysinfo/board_name", d / "board"),
                         ("/etc/shadow", shadow), ("/dev/console", "/dev/null")):
            source = source.replace(old, str(new))
        source = source.replace("boot_hook_add preinit_mount_root ln6001_hold_backup",
                                "ln6001_hold_backup").replace("        sync", "        :")
        result = subprocess.run(["sh", "-s"], input=source.encode(), capture_output=True)
        if case in ("broken", "both"):
            assert result.returncode and backup.exists() and not held.exists()
            assert shadow.read_text().startswith("root::")
        elif case == "absent":
            assert not result.returncode and not held.parent.exists()
        else:
            assert not result.returncode and gzip.decompress(held.read_bytes()) == b"valid"
            assert shadow.read_text().startswith("root:!:")
            assert not backup.exists() and not plain.exists()
        print(case, "PASS")


if __name__ == "__main__":
    for name in ("compressed", "tar", "broken", "both", "absent"):
        exercise(name)
