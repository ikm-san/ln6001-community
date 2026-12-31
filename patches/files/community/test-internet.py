#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the Internet LED service using a private directory and simulated routes."""

from pathlib import Path
import subprocess
import tempfile

base = Path(__file__).resolve().parents[1]
source = (base / "package/ln6001-community/files/usr/sbin/ln6001-internet").read_text()
source = source.replace("/tmp/sysinfo/board_name", "board").replace("/sys/class/leds/", "leds/")
source = source.replace("/var/run/ln6001-internet", "local").replace("/var/run/ln6001-mesh", "mesh")
source = source.replace("/etc/ln6001-mesh/active", "active").replace("/proc/uptime", "uptime")
if "/sys/" in source or "/dev/" in source.replace("/dev/null", ""):
    raise RuntimeError("Unexpected hardware path")
mock = """
ip() {
    case "$1" in
        -4) [ "$test4" != no_route ] ;;
        -6) [ "$test6" != no_route ] ;;
        *) exit 2 ;;
    esac && echo default via mock
}
ping() {
    case "$1" in
        -4) [ "$test4" = up ] ;;
        -6) [ "$test6" = up ] ;;
        *) exit 2 ;;
    esac
}
sleep() {
    case "$1" in
        30|10) return 0 ;;
        120) exit 0 ;;
        *) exit 2 ;;
    esac
}
"""
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    (d / "board").write_text("linksys,ln6001\n")
    (d / "uptime").write_text("180.0 1.0\n")
    colors = ["red", "green", "blue", "white"]
    lamps = {c: d / "leds" / (c + ":status") for c in colors + ["other"]}
    for lamp in lamps.values():
        lamp.mkdir(parents=True)
        (lamp / "trigger").write_text("[none]\n")
        (lamp / "max_brightness").write_text("100\n")
    for state4 in ("up", "down", "no_route"):
        for state6 in ("up", "down", "no_route"):
            for protected in ("none", "white"):
                wanted = colors[(state4 == "up") + 2 * (state6 == "up")]
                for color, lamp in lamps.items():
                    (lamp / "brightness").write_text("7\n")
                    (lamp / "trigger").write_text("[timer]\n" if color == protected else "[none]\n")
                subprocess.run(["/bin/sh", "-c", mock + source], cwd=tmp, timeout=3, check=True,
                               env={"PATH": "/usr/bin:/bin", "test4": state4, "test6": state6})
                assert (d / "local").read_text().split() == ["180", str(colors.index(wanted))]
                for color, lamp in lamps.items():
                    expected = 7 if color in ("other", protected) else 100 if color == wanted else 0
                    if int((lamp / "brightness").read_text()) != expected:
                        raise RuntimeError((state4, state6, protected, color))
    (d / "active").write_text("satellite\n")
    (d / "mesh").mkdir()
    sample = d / "mesh/uplink"
    mock_leaf = "ip() { exit 3; }; ping() { exit 4; }; sleep() { [ \"$1\" = 30 ] || exit 0; };\n"
    for report, wanted in [(None, "red"), ("121 0", "red"), ("121 1", "green"),
                           ("121 2", "blue"), ("121 3", "white"), ("120 3", "red"),
                           ("181 3", "red"), ("180 4", "red"), ("none 3", "red")]:
        if report:
            sample.write_text(report + "\n")
        for lamp in lamps.values():
            (lamp / "trigger").write_text("[none]\n")
        subprocess.run(["/bin/sh", "-c", mock_leaf + source], cwd=tmp, timeout=3, check=True)
        for color in colors:
            assert int((lamps[color] / "brightness").read_text()) == (100 if color == wanted else 0)
print("PASS 18 routed and 9 satellite LED cases, including stale reports and protected triggers")
