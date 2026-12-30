#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Test mesh dispatch, profile validation and mutual acknowledgement offline."""
import base64
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
import time

base = Path(__file__).resolve().parents[1] / "package/ln6001-community"
files = base / "files"
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    for rel in ("etc/rc.wps/20-ln6001-mesh", "usr/libexec/rpcd/ln6001.mesh"):
        body = (files / rel).read_text().replace("/var/run/ln6001-mesh", temp)
        body = body.replace("/etc/ln6001-mesh", temp + "/saved")
        body = body.replace("/usr/sbin/ln6001-mesh pair", "touch started")
        body = body.replace("/etc/rc.wps/40-wps_ap", "touch ordinary")
        (root / Path(rel).name).write_text(body)
    rpc = ["sh", root / "ln6001.mesh"]
    assert json.loads(sp.check_output(rpc + ["list"])) == {"status": {}, "action": {"command":"string"}}
    assert json.loads(sp.check_output(rpc + ["call", "status"]))["state"] == "idle"
    for mode, held, event, starts, handled in [
            ("idle", 0, "released", True, True),
            ("idle", 1, "released", True, True),
            ("idle", 2, "released", True, True),
            ("idle", 4, "pressed", False, False),
            ("idle", 3, "released", False, True),
            ("idle", 8, "released", False, True),
            ("idle", 9, "released", False, True),
            ("saved", 4, "released", False, True),
            ("saved", 1, "released", False, False),
            ("request", 1, "released", False, True),
            ("request", 5, "released", False, True)]:
        (root / "saved").unlink(missing_ok=True)
        (root / "request").unlink(missing_ok=True)
        if mode != "idle":
            (root / mode).touch()
        r = sp.run(["sh", root / "20-ln6001-mesh"], cwd=root,
                   env=dict(os.environ, ACTION=event, SEEN=str(held)))
        assert (r.returncode == 0) == handled
        assert (root / "started").exists() == starts
        assert (root / "ordinary").exists() == (mode=="idle" and event=="released" and 3<=held<=8)
        (root / "ordinary").unlink(missing_ok=True)
        (root / "started").unlink(missing_ok=True)
    assert json.loads(sp.check_output(rpc + ["call", "status"]))["state"] == "waiting"
    print("PASS WPS dispatch and status RPC")

    config = files / "usr/libexec/ln6001-mesh-config"
    service = (files / "usr/sbin/ln6001-mesh").read_text()
    # Drive the real listener and worker cleanup with synthetic probe outcomes.
    listener = service[service.index("listen() {"):service.index('case "${1:-}" in')]
    listener = listener.replace("/tmp/ln6001-fresh", "fresh")
    listener = listener.replace("/usr/libexec/ln6001-ble probe", "probe")
    listener = listener.replace("/usr/sbin/ln6001-mesh join", "join")
    listener = listener.replace("sha256sum /etc/shadow /etc/config/network /etc/config/wireless /etc/config/firewall /etc/config/dhcp", "sha256sum fresh")
    helpers = config.read_text()
    cleanup = helpers[helpers.index("purge_session() {"):helpers.index("rollback_pair() {")]
    for failure, expected in (("failed", 2), ("timeout", 2), ("cancel", 1),
                              ("overlap", 1), ("edited", 1), ("expired", 1),
                              ("success", 1), ("repeated", 3)):
        with tempfile.TemporaryDirectory() as stage:
            run = Path(stage)
            (run / "fresh").touch()
            mock = """set -eu
dir=$PWD
saved=./saved
n=0
sleep() { :; }
fresh() { [ -s expires ] && [ ! -e "$saved" ] && sha256sum -c factory >/dev/null 2>&1; }
probe() { return 0; }
join() {
    n=$((n+1))
    [ "$n" -lt 5 ] || exit 1
    cat expires >>attempts
    if [ "$n" -gt 1 ] && [ "$cause" != repeated ]; then cause=success; fi
    touch request owner
    rm -f error
    case "$cause" in
        success) mkdir saved; touch saved/active; return 0;;
        expired) : >expires; echo failed >error;;
        edited) echo changed >fresh; echo failed >error;;
        cancel) :;;
        repeated) echo failed >error;;
        *) echo "$cause" >error;;
    esac
    purge_session
}
"""
            sp.run(["sh", "-c", mock + listener + cleanup + "\nlisten"], cwd=run,
                   env=dict(os.environ, cause=failure), check=True, timeout=4)
            attempts = (run / "attempts").read_text().splitlines()
            assert len(attempts) == expected and len(set(attempts)) == 1, failure
            assert not (run / "factory").exists() and not (run / "expires").exists()
    print("PASS bounded satellite retries, cancellation, changed settings and original deadline")
    # Exercise the actual automatic satellite eligibility checks with no radios.
    guard = service[service.index("fresh() {"):service.index("listen() {")]
    guard = guard.replace("/sys/class/net/wan/carrier", "wan")
    (root / "gates").write_text("""set -eu
saved=saved
port_hold=hold
port_free() { [ ! -e wired ]; }
clean_uci() { [ ! -e editing ]; }
iw() { if [ "$#" = 1 ]; then echo 'Interface test'; else cat stations; fi; }
""" + guard + """
rm -f request saved
test ! -e factory
if fresh; then exit 1; fi
echo 0 >wan
: >stations
: >config
sha256sum config >factory
echo 999999999 >expires
fresh
for f in request.block saved hold wired editing; do
    touch "$f"
    if fresh; then exit 1; fi
    rm "$f"
done
for f in wan stations config; do
    cp "$f" before
    echo 1 >"$f"
    if fresh; then exit 1; fi
    mv before "$f"
done
fresh
echo 0 >expires
if fresh; then exit 1; fi
rm -f factory expires config wan stations
""")
    sp.run(["sh", "gates"], cwd=root, check=True)
    print("PASS satellite window, WAN, saved settings, config edits and clients")
    # Exercise the UCI commands with a fixed draw for a single enrollment.
    # An allocation left to netifd can change when a cold boot creates the
    # backhaul before the client APs.
    start = service.index("backhaul() {")
    body = service[start:service.index("station() {", start)]
    def backhaul(role, draw):
        shell = r"""
set -eu
role=$1
slot=1
roam_stage() { :; }
draw=$2
suffix=01234567
clients=lan
progress() { :; }
regional() { :; }
random() { test "$1" = 5 && echo "$draw"; }
q() { if [ "$1" = batch ]; then cat >/dev/null; else echo "$*"; fi; }
wifi() { echo "wifi $*"; }
die() { exit 1; }
""" + body + "\nbackhaul\n"
        return sp.run(["sh", "-c", shell, "mesh", role, draw], cwd=root,
                      text=True, capture_output=True)
    (root/"secret").write_bytes(b"0"*48)
    for role in ("controller", "satellite"):
        result = backhaul(role, "0123456789")
        assert result.returncode == 0, result.stderr
        lines = result.stdout.splitlines()
        mld = "set wireless.lnback.macaddr=02:01:23:45:67:89"
        assert mld in lines, "Mesh identity depends on radio startup order"
        assert lines.index(mld) < lines.index("commit wireless") < lines.index("wifi reload")
        links = [v.split("=")[1] for v in lines if v.startswith("add_list wireless.lnback.radio_macaddr=")]
        assert links == (["02:01:23:45:67:89", "06:01:23:45:67:89"] if role == "controller" else [])
        assert not any("default_radio" in v and "macaddr=" in v for v in lines)
        for draw in ("", "abc", "x123456789"):
            bad = backhaul(role, draw)
            assert bad.returncode != 0 and "commit wireless" not in bad.stdout
    (root/"secret").unlink()
    print("PASS persistent backhaul and per-link addresses on both roles")
    # Use disposable configuration copies. Check interruption before the
    # pairing save, after activation, and during a retry in the same boot.
    phase = service[service.index("    early)\n")+len("    early)\n"):].split("exit 0;;",1)[0]
    pre = service.split("\n    set_role\n",1)[1].split("    network_up\n",1)[0]
    code = config.read_text() + r"""
dir="$PWD/run"
saved="$PWD/saved-pair"
port_hold="$PWD/hold"
override="$PWD/overlay"
mkdir -p "$dir/delta" "$override"
cd "$dir"
isolate_port() { touch "$dir/isolated"; }
network_up() { :; }
overrides() { :; }
progress() { :; }
sync() { :; }
port_free() { [ "$plugged" = no ]; }
drop_paths() { :; }
refresh() { :; }
abort_update() { :; }
early() {
""" + phase + r"""
}
transient() {
    touch peer ble-result profile confirmed request owner delta/wireless
    mkdir -p original
}
set -eu
plugged=yes
""" + pre + r"""
test -f "$port_hold"
early
test -f isolated
rm isolated
mkdir -p "$saved"; echo controller >"$saved/active"
early
test ! -f isolated
test ! -e "$port_hold"
rm "$saved/active";rmdir "$saved"
plugged=no
transient
recover
for name in peer ble-result profile confirmed request owner delta/wireless original; do
    test ! -e "$name"
done
test -d delta
"""
    sp.run(["sh","-c",code],cwd=root,check=True)
    print("PASS interrupted pairing, boot-time port isolation and clean retry")

    conf = files / "usr/libexec/ln6001-mesh-config"
    def valid(text):
        (root/"input").write_text(text)
        return sp.run(["sh", "-c", '. "$1"; valid input', "sh", conf],
                      cwd=root).returncode == 0
    sample = "Home 1\nSecure!123\nsae-mixed\n1\n"*2 + "Home 6\nSecure!456\nsae\n2\n"
    assert valid(sample)
    for invalid in (sample[:-3], sample+"extra\n", sample.replace("sae\n","none\n"),
                    sample.replace("Home 1", "x"*33), sample.replace("Secure!456", "short"),
                    sample.replace("Secure!123", "bad'input"), sample.replace("sae\n","sae-mixed\n"),
                    sample.replace("Home 1","new\nline")):
        assert not valid(invalid)
    print("PASS three-band Wi-Fi policy and profile rejection")
    src = (base / "src/profile.c").read_text()
    assert '"br-mesh"' in src and '192.0.2.1' in src
    local = src.replace('"br-mesh"', '"lo"').replace('192.0.2.1', '127.0.0.1').replace('192.0.2.2','127.0.0.1')
    c = root / "profile.c"
    c.write_text(local.replace("/var/run/ln6001-mesh", temp))
    exe = root / "transport"
    sp.run(["cc","-Wall","-Werror",c,"-lssl","-lcrypto","-o",exe],check=True)
    key = os.urandom(24).hex().encode()
    profile = root / "profile"
    profile.write_text(sample)
    srv = sp.Popen([exe,"serve"],stdin=sp.PIPE)
    try:
        srv.stdin.write(key)
        srv.stdin.close()
        time.sleep(.2)
        assert srv.poll() is None
        def check(k, ok, action="fetch"):
            r = sp.run([exe,action],input=k,capture_output=True,timeout=8)
            assert (r.returncode == 0) == ok
            assert r.stdout == (profile.read_bytes() if ok and action=="fetch" else b"")
        check(key, True)
        check(b"1"*48, False)
        check(key[:46], False)
        assert not (root/"confirmed").exists()
        (root/"current").write_bytes(b"different\n")
        (root/"public").write_bytes(base64.b64encode(os.urandom(32)))
        check(key, False, "confirm")
        assert not (root/"confirmed").exists()
        (root/"current").write_text(sample)
        check(key, True, "confirm")
        check(key, True, "confirm")
        assert (root/"confirmed").read_text()==sample
        assert not list(root.glob("sent-*"))
        (root/"public").write_bytes(base64.b64encode(os.urandom(32)))
        check(key, False, "confirm")
        (root/"next").write_bytes(b"z"*1024)
        (root/"next").replace(profile)
        check(key, False)
        print("PASS authenticated transfer, confirmation, stale data and peer-key pinning")
    finally:
        srv.terminate()
        srv.wait()

# Model driver port recreation and busy resources without changing host networking.
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    body = (files / "usr/libexec/ln6001-mesh-wire").read_text()
    body = body.replace("/sys/class/net/", "net/").replace("/var/run/netns/", "ns/")
    body = body.replace("/proc/sys/net/ipv6/conf/", "v6/")
    trial = r"""
set -eu
role=satellite
saved=pair
mac=02:00:00:00:00:01
mkdir -p pair net/br-mesh/brif/mlsta10 net/mlsta10 v6/mesh-wifi ns
echo 4 >net/br-mesh/ifindex
echo 1500 >net/mlsta10/mtu
echo 1500 >net/br-mesh/mtu
echo 02:00:00:00:00:02 >net/br-mesh/address
get() { test "$1" = wireless.lnback.macaddr && cat net/br-mesh/address; }
ip() {
    echo "$*" >>calls
    case "$*" in
        "netns add lnradio") mkdir ns/lnradio;;
        "netns del lnradio") rmdir ns/lnradio;;
        "link set "*" mtu 1560") echo 1560 >"net/$3/mtu";;
        "-n lnradio link add mesh-wifi type vxlan "*) test ! -e fail || return 1;;
        "-n lnradio link set mesh-wifi netns 1") mkdir net/mesh-wifi;;
        "link del mesh-wifi") test ! -e stuck && rmdir net/mesh-wifi;;
    esac
}
echo 02:00:00:00:00:03 >pair/mld
if radio_path; then exit 1; fi
test ! -e calls
echo "$mac" >pair/mld
mkdir ns/lnradio
if radio_path; then exit 1; fi
radio_drop
rmdir ns/lnradio
touch fail
if radio_path; then exit 1; fi
radio_drop
test ! -e ns/lnradio
rm fail
radio_path
grep -q "neigh replace 169.254.240.13 lladdr $mac nud permanent dev lnframe" calls
grep -q "link set mesh-wifi mtu 1500" calls
test "$(cat v6/mesh-wifi/disable_ipv6)" = 1
: >calls
echo 1500 >net/mlsta10/mtu
radio_path
test "$(cat net/mlsta10/mtu)" = 1560
if grep -q 'netns add' calls; then exit 1; fi
echo 6 >net/br-mesh/ifindex
radio_path
test "$(cat owns-radio)" = 6
links=
touch stuck
if set_path; then exit 1; fi
test -e owns-radio
grep -qx "link set mesh-wifi nomaster" calls
grep -qx "link set mesh-wifi down" calls
rm stuck
set_path
test ! -e owns-radio && test ! -e ns/lnradio && test ! -e net/mesh-wifi
"""
    sp.run(["sh", "-s"], input=body + "\n" + trial, cwd=root, text=True, check=True)
    print("PASS pinned unicast, namespace conflicts, MTU restoration and link cleanup")

# A brief roam must close the bridge immediately. Only a freshly verified peer
# may reuse a disconnected tunnel. An absent peer falls through to teardown.
with tempfile.TemporaryDirectory() as temp:
    step = service.split("\nprogress monitor\n", 1)[1].split('    case "$links" in', 1)[0]
    step = step[step.index("\n    observe\n"):].replace("/sys/class/net/", "net/")
    probe = r"""
set -eu
mkdir -p net/mesh-wifi
touch net/mesh-wifi/master owns-radio
test_link() {
    local first="$1" valid="$2" next="$3" wired="$4" action="$5" result="$6"
    local seen=0 held=0 closed=0 links=
    allowed() { test "$valid" = yes; }
    observe() {
        seen=$((seen+1))
        if [ "$seen" = 1 ]; then links="$first"; else links="$next"; fi
    }
    ip() {
        test "$*" = 'link set dev mesh-wifi nomaster down' || exit 1
        closed=1
    }
    sleep() {
        test "$closed:$1" = 1:1 || exit 1
        held=$((held+1))
    }
""" + step + r"""
    test "$closed:$held:$seen:$links" = "$action:$result"
}
test_link both yes '' 0 0:0:1 both
test_link '' yes both 0 1:1:2 both
test_link '' yes '' 0 1:1:2 ''
test_link '' no both 0 1:1:1 ''
test_link '' yes both 1 0:0:1 ''
rm owns-radio
test_link '' yes both 0 0:0:1 ''
touch owns-radio
rm net/mesh-wifi/master
test_link '' yes both 0 0:0:1 ''
"""
    sp.run(["sh", "-s"], input=probe, cwd=temp, text=True, check=True)
    print("PASS bounded roam recheck, revoked authorization and wired isolation")
