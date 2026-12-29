#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise dnsmasq's real probe callbacks without opening a network socket."""
from pathlib import Path
import os
import signal
import subprocess
import tempfile
import time

init = (Path(__file__).resolve().parents[1] /
        "package/network/services/dnsmasq/files/dnsmasq.init").read_text()
functions = init[init.index("dhcp_probe_now()"):init.index("# A section which gets a DHCPv4")]
reload = init[init.index("reload_service()"):init.index("\t# After boot, only have")]
script = r"""#!/bin/bash
DHCPPROBEDIR=$PWD
DHCPPROBEMAX=1
# The managed fixture runs inside a short-lived service instance.
grep() { if [ "$3" = /proc/self/cgroup ]; then [ -e managed ]; else command grep "$@"; fi; }
network_flush_cache() { :; }
devstatus() { echo true; }
jsonfilter() { cat; }
udhcpc() {
    echo attempt >>calls
    case "$(cat mode)" in
        servicefree) sleep .2; return 1;;
        serviceother) sleep .2; return 0;;
        group) echo free >mode; sleep 5;;
        killed) echo free >mode; kill -KILL "$BASHPID";;
        failed) return 143;;
        other) return 0;;
        free) return 1;;
        *) exit 100;;
    esac
}
""" + (functions + reload).replace("/etc/init.d/dnsmasq reload", '"$TEST_INIT" reload') + r"""
    echo run >>runs
    dhcp_probe_begin
    dhcp_check test0
    echo "$?" >>answers
}
exec 1000>guard
flock 1000
case "$1" in
    reload) reload_service;;
    stop) rm -f test0.*;;
    replace) echo "0 - replacement" >test0.probing;;
    hold) echo 1 >"test0.res.$(awk '{print $3}' test0.probing)";;
esac
exit 0
"""
# Run the independent scenarios together, including a late callback after
# another configuration has replaced the original device token.
with tempfile.TemporaryDirectory() as tmp:
    runner = Path(tmp) / "probe"
    runner.write_text(script)
    runner.chmod(0o700)

    def invoke(path, command):
        with subprocess.Popen([runner, command], cwd=path, start_new_session=True,
                              env=dict(os.environ, TEST_INIT=str(runner))) as proc:
            assert proc.wait(timeout=4) == 0
            return proc.pid

    def count(path):
        return len(path.read_text().splitlines()) if path.exists() else 0

    cases = {
        "servicefree": ("servicefree", 1, "0"),
        "serviceother": ("serviceother", 1, "1"),
        "killed": ("killed", 2, "0"),
        "group": ("group", 2, "0"),
        "failed": ("failed", 2, None),
        "other": ("other", 1, "1"),
        "free": ("free", 1, "0"),
        "stop": ("killed", 1, None),
        "replace": ("killed", 1, None),
        "hold": ("killed", 1, "1"),
    }
    for case, (mode, _, _) in cases.items():
        folder = Path(tmp) / case
        folder.mkdir()
        (folder / "mode").write_text(mode + "\n")
        if case.startswith("service"):
            (folder / "managed").touch()
        group = invoke(folder, "reload")
        if case.startswith("service"):
            assert (folder / "answers").read_text().splitlines() == [cases[case][2]], case
        for _ in range(150):
            if count(folder / "calls"):
                break
            time.sleep(.01)
        assert count(folder / "calls") == 1, case
        if case == "group":
            time.sleep(.2)
            worker = int((folder / "test0.probing").read_text().split()[1])
            assert group != os.getpgrp() and os.getpgid(worker) == group
            os.killpg(group, signal.SIGKILL)
        if case in ("stop", "replace", "hold"):
            invoke(folder, case)
    time.sleep(4.5)
    for case, (_, calls, expected) in cases.items():
        folder = Path(tmp) / case
        result = folder / "test0.dhcp"
        actual = result.read_text().strip() if result.exists() else None
        assert count(folder / "calls") == calls and actual == expected, (case, count(folder / "calls"), actual)
        if case in ("stop", "replace"):
            assert count(folder / "runs") == 1, case
        if case == "replace":
            assert (folder / "test0.probing").read_text().endswith(" replacement\n")
        if expected is not None:
            assert not (folder / "test0.probing").exists(), case
        if case == "stop":
            assert not list(folder.glob("test0.*"))
    print("PASS DHCP from short-lived services, worker and process group loss, bounded retry, competing server, stop, replacement and queued result")