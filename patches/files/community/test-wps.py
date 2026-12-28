#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the station button handler against mock ubus and supplicant state."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
handler = root / "package/network/config/wifi-scripts/files/etc/rc.wps/50-wps_sta"
# Supplicant line, legacy marker, hold time, action, expected Multi-AP flag.
# None means the station handler should not start a session.
cases = [
    ("", False, 4, "released", False),
    ("multi_ap_backhaul_sta=0", False, 4, "released", False),
    ("multi_ap_backhaul_sta=1", False, 3, "released", True),
    ("\tmulti_ap_backhaul_sta=1 ", False, 4, "released", True),
    ("#multi_ap_backhaul_sta=1", False, 4, "released", False),
    ('ssid="multi_ap_backhaul_sta=1"', False, 4, "released", False),
    ("multi_ap_backhaul_sta=10", False, 4, "released", False),
    (None, True, 4, "released", True),
    (None, False, 4, "released", False),
    ("multi_ap_backhaul_sta=1", False, 1, "released", None),
    ("multi_ap_backhaul_sta=1", False, 4, "pressed", None),
]
mock = """ubus() {
    case "$2" in
        list) echo wpa_supplicant.bsta1;;
        call) echo "$*" >> calls;;
    esac
}
"""
with tempfile.TemporaryDirectory() as tmp:
    directory = Path(tmp)
    script = directory / "handler"
    # Keep the original shell dispatch. Skip the asynchronous listener.
    body = handler.read_text().replace("/var/run/", "./")
    assert body.count("wps_catch_credentials &") == 1
    script.write_text(mock + body.replace("wps_catch_credentials &", ":"))
    config = directory / "wpa-supplicant-bsta1.conf"
    marker = directory / "wpa_supplicant-bsta1.conf.is_multiap"
    calls = directory / "calls"
    for line, legacy, hold, action, expected in cases:
        for file in (config, marker, calls):
            file.unlink(missing_ok=True)
        if line is not None:
            config.write_text("network={\n" + line + "\n}\n")
        if legacy:
            marker.touch()
        result = subprocess.run(
            ["/bin/sh", str(script)], cwd=tmp,
            env={"PATH": "/usr/bin:/bin", "SEEN": str(hold), "ACTION": action},
        )
        if expected is None:
            assert result.returncode == 1 and not calls.exists(), (line, action)
        else:
            arg = ' { "multi_ap": true }' if expected else ""
            assert result.returncode == 0, line
            assert calls.read_text() == "-S call wpa_supplicant.bsta1 wps_start" + arg + "\n", line
print(len(cases), "WPS cases passed")
