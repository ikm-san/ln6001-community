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
    # Use the same primary and occupied spectrum as the JP mesh radios.
    rules = ("country JP: DFS-JP\n(5925 - 6425 @ 320), (N/A, 23), (N/A), NO-OUTDOOR\n"
             "country JP: DFS-JP\n(5945 - 6425 @ 320), (N/A, 23), (N/A), NO-OUTDOOR, AUTO-BW\n"
             "country JP: DFS-JP\n")
    modes = "EHT80\nEHT160\nEHT320\n"
    phy = "".join(f"* {f}.0 MHz [{(f-(5000 if f<5900 else 5950))//5}] (23.0 dBm)\n"
                  for f in (*range(5180, 5260, 20), *range(5955, 6275, 20)))
    selector = helpers[helpers.index("mesh_width() {"):helpers.index("# One frame")]
    dfs = "".join(f"* {f} MHz\n  Channel widths: 20MHz VHT80 VHT160\n" +
                  ("  Radar detection\n  DFS state: usable\n  DFS CAC time: 60000 ms\n" if f>=5260 else "")
                  for f in range(5180, 5340, 20))
    def backhaul(role, draw, reg=rules, caps=modes, channels=phy, block=dfs):
        (root/"channels").write_text(block)
        (root/"reg").write_text(reg)
        (root/"modes").write_text(caps)
        (root/"phy").write_text(channels)
        shell = selector + r"""
set -eu
role=$1
slot=1
roam_stage() { :; }
draw=$2
suffix=01234567
clients=lan
progress() { :; }
iw() {
    case "$1:${3:-}" in
        phy:info) echo "radar detect widths: { 80 MHz, 160 MHz }"; cat phy;;
        phy:channels) cat channels;;
        *) cat "$1";;
    esac
}
jsonfilter() { cat modes; }
regional() { mesh_mode=$(mesh_width); }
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
        for block, width in [(dfs, 160), (dfs.replace("usable", "available"), 160),
                             (dfs.replace("usable", "unavailable", 1), 80),
                             (dfs.replace("60000 ms", "600000 ms"), 80),
                             (dfs.replace("VHT160", "", 1), 80),
                             (dfs.replace("Radar detection", "disabled"), 80),
                             (dfs.replace("5320", "5340"), 80), ("", 80)]:
            trial = backhaul(role, "0123456789", block=block)
            assert trial.returncode == 0, trial
            assert f"set wireless.radio1.htmode=EHT{width}" in trial.stdout.splitlines()
        for reg, caps, channels, expected in [
                (rules, modes, phy, "EHT320"),
                (rules, modes.replace("EHT320", ""), phy, "EHT160"),
                (rules.replace("@ 320", "@ 160", 1), modes, phy, "EHT160"),
                (rules, modes, phy.replace("5955.0", "disabled"), "EHT160"),
                (rules, modes, phy.replace("[61]", "[61] (no 320MHz)"), "EHT160"),
                (rules, modes, phy.replace("[61]", "[61] (no IR)"), "EHT80"),
                (rules, modes, phy.replace("[49]", "[49] (radar detection)"), "EHT80"),
                (rules, "", phy, "EHT80"),
                (rules.replace("@ 320", "@ 80"), modes, phy, "EHT80"),
                (rules, modes, phy.replace("[37]", "[37] (disabled)"), None),
                (rules, modes, phy.replace("[40]", "[40] (radar detection)"), None),
                (rules.replace("JP:", "US:", 1), modes, phy, None)]:
            trial = backhaul(role, "0123456789", reg, caps, channels, block="")
            if expected is None:
                assert trial.returncode and not trial.stdout, trial
            else:
                assert trial.returncode == 0, trial
                for radio, channel, width in [(1, 36, "EHT80"), (2, 37, expected)]:
                    assert f"set wireless.radio{radio}.channel={channel}" in trial.stdout.splitlines()
                    assert f"set wireless.radio{radio}.htmode={width}" in trial.stdout.splitlines()
    (root/"secret").unlink()
    # An upgrade keeps its previous width, even if a new pairing can go wider.
    allowed = service[service.index("allowed() {"):service.index("observe() {")]
    allowed = allowed.replace("/sys/class/net/lan4/master", "no-lan4").replace("/tmp/ln6001-radio/country", "country")
    (root/"country").write_text("JP\n")
    check = allowed + r"""
role=controller
mesh_mode=$1
saved_mode=$2
five_mode=$3
nft() { echo reject; }
get() {
    case "$1" in
        network.lnmesh.device) echo br-mesh;;
        wireless.lnback.network) echo lnmesh;;
        wireless.lnback.encryption) echo sae;;
        wireless.lnback.ieee80211w) echo 2;;
        wireless.lnback.mlo) echo 1;;
        wireless.radio?.country) echo JP;;
        wireless.radio1.channel) echo 36;;
        wireless.radio2.channel) echo 37;;
        wireless.radio1.htmode) echo "$five_mode";;
        wireless.radio2.htmode) echo "$saved_mode";;
        prplmesh.config.enabled) echo 0;;
        *) return 1;;
    esac
}
allowed
"""
    for maximum in (80, 160, 320):
        for saved in (40, 80, 160, 320, 640):
            for five in (80, 160, 320):
                trial = sp.run(["sh", "-ec", check, "mesh", f"EHT{maximum}", f"EHT{saved}", f"EHT{five}"], cwd=root)
                assert (trial.returncode == 0) == (five <= 160 and 80 <= saved <= maximum), (five, maximum, saved)
    print("PASS JP mesh width selection, fallback, saved profiles and refusal on both roles")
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
    c.write_text(local.replace("/var/run/ln6001-mesh", temp)
                 .replace("/var/run/ln6001-internet", str(root / "internet")))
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
        def check(k, ok, action="fetch", status=b""):
            r = sp.run([exe,action],input=k,capture_output=True,timeout=8)
            assert (r.returncode == 0) == ok
            assert r.stdout == (profile.read_bytes() if ok and action=="fetch" else status)
        guest = root / "visitor"
        guest.write_bytes(b"off\n")
        check(key, False, "visitor")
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
        check(key, True, "visitor", b"off\n")
        guest.write_bytes(b"Visitor\nExample only\n")
        check(b"1"*48, False, "visitor")
        check(key, True, "visitor", guest.read_bytes())
        check(key, True, "visitor-ok")
        assert (root/"visitor.ok").read_bytes() == guest.read_bytes()
        guest.unlink()
        guest.write_bytes(b"New guest\nAnother key\n")
        assert (root/"visitor.ok").read_bytes() != guest.read_bytes()
        guest.unlink()
        check(key, False, "visitor")
        zones = root / "zones"
        zones.write_bytes(b"radio1\nAI\nSample only\nradio0\nIoT\nExample only\n")
        check(b"1"*48, False, "zones")
        check(key, True, "zones", zones.read_bytes())
        check(key, True, "zones-ok")
        assert (root/"zones.ok").read_bytes() == zones.read_bytes()
        assert not (root/"visitor").exists()
        zones.unlink()
        check(key, False, "zones")
        cache = root / "internet"
        stamp = int(time.clock_gettime(time.CLOCK_BOOTTIME))
        for mask in range(4):
            cache.write_text(f"{stamp} {mask}\n")
            check(key, True, "confirm", str(mask).encode())
        for item in [f"{stamp-161} 3", f"{stamp+300} 1", f"{stamp} 5", "missing"]:
            cache.write_text(item)
            check(key, True, "confirm")
        cache.unlink()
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

# A DFS wait on one radio must not take down a previously verified segment
# on the other band. Never reuse an expired profile or write settings here.
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    body = (files / "usr/libexec/ln6001-mesh-guest").read_text()
    body = body.replace("/proc/uptime", "uptime").replace("/sys/class/net/", "net/")
    (root / "segments").write_text(body)
    sp.run(["sh", "-eu"], cwd=root, check=True, input=r'''
. ./segments
slot=1
transport=wireless
role=controller
clean_uci() { test ! -e pending; }
overlay_close() { echo close "$1" >>result; }
visitor_path() { echo open "$1" "$2" >>result; }
zone_source() {
    case "$1" in
        ai) return 1;;
        iot) sed -n '4,6p' current;;
    esac
}
printf 'radio1\nAI\nSample only\nradio0\nIoT\nExample only\n' >zones.ok
cp zones.ok current
echo '100.01 0.00' >uptime
echo 15 >zones.time
zones_publish . error
test "$(cat result)" = 'close lnai1
open br-ln_iot lniot1'
: >result
sed 's/Example/Changed/' zones.ok >current
zones_publish . error
test "$(cat result)" = 'close lnai1
close lniot1'
: >result
transport=none
if zones_resume .; then exit 1; fi
transport=wireless
touch pending
if zones_resume .; then exit 1; fi
rm pending
echo '136.01 0.00' >uptime
if zones_resume .; then exit 1; fi
test ! -s result
echo '110.20 0.00' >uptime
role=satellite
sync=error
tick=1
mkdir -p net/br-lnsiot/bridge net/br-lnsiot/brif/segiot
echo 1 >net/br-lnsiot/brif/segiot/isolated
get() {
    case "$1" in
      wireless.lnsiot) echo wifi-iface;;
      wireless.lnsiot.ifname) echo segiot;;
      wireless.lnsiot.ssid) echo IoT;;
      wireless.lnsiot.key) cat local-key;;
      wireless.lnsiot.device) echo radio0;;
      wireless.lnsiot.encryption) echo psk2+ccmp;;
      wireless.lnsiot.mode) echo ap;;
      wireless.lnsiot.network) echo lnsiot;;
      wireless.lnsiot.ieee80211w|wireless.lnsiot.disabled|network.lnsiotbr.ipv6) echo 0;;
      network.lnsiotbr.ln6001_segment|wireless.lnsiot.isolate|wireless.lnsiot.bridge_isolate) echo 1;;
      network.lnsiot) echo interface;;
      network.lnsiot.device|network.lnsiotbr.name) echo br-lnsiot;;
      network.lnsiot.proto) echo none;;
      *) return 1;;
    esac
}
q() { touch wrote; return 1; }
nft() { echo reject; }
ip() { :; }
hostapd_cli() { echo state=ENABLED; }
echo 'Example only' >local-key
zones_resume .
test "$(cat result)" = 'close lnai1
open br-lnsiot lniot1'
: >result
echo different >local-key
zones_resume .
test "$(cat result)" = 'close lnai1
close lniot1'
: >result
echo 'Example only' >local-key
echo 0 >net/br-lnsiot/brif/segiot/isolated
zones_resume .
test "$(cat result)" = 'close lnai1
close lniot1'

# The satellite can finish joining 6 GHz before the 5 GHz AP has
# completed its own CAC. Revalidate only the previous snapshot.
echo 1 >net/br-lnsiot/brif/segiot/isolated
saved=state
mkdir -p state
touch state/active
sync=error
tick=5
cp zones.ok original
cp zones.ok zones
transfer_profile() {
    test "$1" = zones && test -s remote || return 1
    cat remote
}
echo 15 >zones.time
echo '110.01 0.00' >uptime
: >result
zones_poll
test "$(cat zones.time)" = 15
cp original remote
zones_poll
test "$(cat zones.time)" = 110
echo '162.01 0.00' >uptime
: >result
zones_poll
grep -qx 'open br-lnsiot lniot1' result
: >result
sed 's/Example/Changed/' original >remote
zones_poll
test ! -s zones.ok
test ! -s zones.time
test "$(cat result)" = 'close lnai1
close lniot1'
# Do not wait for the normal five-tick refresh after a path returns.
cp original zones.ok
cp original remote
echo 150 >zones.time
tick=6
transport=none
zones_poll
: >result
zones_apply() { echo refreshed >>result; }
transport=wireless
sync=applied
zones_poll
test "$(cat result)" = refreshed
: >result
zones_poll
test ! -s result
sync=error
tick=10
echo '300.01 0.00' >uptime
zones_poll
test "$(cat zones.time)" = 150
test "$(cat result)" = 'close lnai1
close lniot1'
test ! -e wrote

''', text=True)
    print("PASS segment recovery, expiration, credential changes and port isolation")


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
    local seen=0 held=0 closed=0 links= now=100 recover_until=0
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
    if [ "$closed" = 1 ]; then test "$recover_until" = 115; else test "$recover_until" = 0; fi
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
    poll = service.split("    # After a live link loss", 1)[1]
    poll = poll[poll.index('    if [ -n "$links"'):poll.index('    if [ "$role" = satellite ]; then supervise; fi')]
    sp.run(["sh", "-s"], input=r"""
set -eu
check() {
    now=$1 links=$2 wired=$3 recover_until=115
    update=$((now+3))
""" + poll + r"""
    test "$update:$recover_until" = "$4"
}
check 101 '' 0 102:115
check 114 '' 0 115:115
check 115 '' 0 118:115
check 110 both 0 113:0
check 110 '' 1 113:0
""", cwd=temp, text=True, check=True)
    print("PASS bounded roam recheck, revoked authorization and wired isolation")


with tempfile.TemporaryDirectory() as temp:
    code = (base / "files/usr/sbin/ln6001-mesh").read_text()
    probe = "set -eu\n" + code[code.index("startup_fetch() {"):code.index("supervise() {")] + r"""
saved=.
touch active
tick=0
sync=pending
state=connected
transport=wireless
wired=0
startup_retry=1
fetch_failures=0
count=0
width=EHT160
ready=0
ok=0
logger() { :; }
station() { test "$1" = retry-pair || exit 1; count=$((count+1)); }
fronts_up() { test "$ready" = 1; }
get() { echo "$width"; }
transfer_profile() { test "$ok" = 1; }
split_profile() { :; }
apply_profile() { :; }
touch affiliates peer
three() { satellite_sync; satellite_sync; satellite_sync; }
three
ready=1
wired=1; three; wired=0
width=EHT80; three; width=EHT160
touch request; three; rm request
state=degraded; three; state=connected
satellite_sync; satellite_sync
test "$count:$fetch_failures" = 0:2
satellite_sync; three
test "$count:$startup_retry" = 1:0
startup_retry=1
ok=1; satellite_sync
test "$sync" = applied
ok=0; three
test "$count:$startup_retry" = 1:0
# A complete link loss after confirmation gets one new recovery budget.
transport=none; satellite_sync; transport=wireless
ready=0; three
test "$count:$fetch_failures" = 1:0
ready=1; three
test "$count:$startup_retry" = 2:0
# Reattachment itself can go offline. That must not arm an endless loop.
transport=none; satellite_sync; transport=wireless; three
test "$count:$startup_retry" = 2:0
ok=1; satellite_sync
ok=0; three
test "$count" = 2
"""
    probe = probe.replace("/usr/libexec/ln6001-mlo", "station")
    sp.run(["sh", "-s"], input=probe, cwd=temp, text=True, check=True)
    print("PASS bounded satellite startup retry and exclusions")

with tempfile.TemporaryDirectory() as temp:
    probe = service[service.index("width_failed() {"):service.index("allowed() {")] + selector + r"""
set -eu
dir=.
saved=.
touch active
role=controller
ap=DISABLED bh=DISABLED six=ENABLED mode=EHT160 off=0 dirty=0 calls=0
get() { case "$1" in *.htmode) echo "$mode";; *) echo "$off";; esac; }
clean_uci() { test "$dirty" = 0; }
hostapd_cli() {
    case "$2" in front1) echo state=$ap;; front2) echo state=$six;; mlap10_link0) echo state=$bh;; *) exit 1;; esac
}
ubus() {
    test "$*" = 'call network.wireless reconf {"device":"radio1"}' || exit 1
    calls=$((calls+1))
    return 1
}
logger() { :; }
for ap in ENABLED DFS '' ACS; do width_watch 10; width_watch 50; done
ap=DISABLED
for bh in ENABLED DFS '' ACS; do width_watch 10; width_watch 50; done
bh=DISABLED
for flag in 'dirty=1' 'off=1' 'six=DFS' 'mode=EHT80'; do
    export "$flag"
    width_watch 10; width_watch 50
    dirty=0 off=0 six=ENABLED mode=EHT160
done
for file in request updating; do touch "$file"; width_watch 10; width_watch 50; rm "$file"; done
width_watch 60; width_watch 89; ap=DFS; width_watch 90; ap=DISABLED
width_watch 100; width_watch 129
test "$calls" = 0
width_watch 130; width_watch 170
test "$calls" = 1 && test -f force80 || exit 1
jsonfilter() { touch unexpected; }
if mesh_160 || test -e unexpected; then exit 1; fi
rm force80
role=satellite bh=ENABLED retry_width=0
width_watch 180; width_watch 210; width_watch 250
test "$calls" = 2
"""
    sp.run(["sh", "-ec", probe], cwd=temp, check=True)
    print("PASS one narrow retry, CAC, transient failure, admin and edit guards")

# Radio widths come from the MLO interface, rates belong to one station.
metrics = service[service.index("widths() {"):service.index("status() {")]
sample = """channel 37 (6135 MHz), width: 320 MHz, center1: 6105 MHz
channel 36 (5180 MHz), width: 160 MHz, center1: 5250 MHz
"""
for role, dev in (("controller", "mlap10"), ("satellite", "mlsta10")):
    cmd = metrics + '\nrole=' + role + '\niw() { test "$2" = ' + dev + ' && cat; }\nwidths'
    for data, five, six in ((sample,160,320), (sample.replace('160 MHz','320 MHz'),None,320),
                            (sample.splitlines()[1],160,None), ('',None,None)):
        assert json.loads(sp.check_output(["sh","-ec",cmd],input=data,text=True)) == {"5 GHz":five,"6 GHz":six}
station = """Station 02:00:00:00:00:01 (on mlsta10)
 signal: -58 dBm
 tx bitrate: 2882.3 MBit/s 160MHz
 rx bitrate: 1441.2 MBit/s 80MHz
Station 02:00:00:00:00:02
 signal: 0 dBm
 tx bitrate: unknown
"""
out = sp.check_output(["sh","-ec",metrics+"\nstation_metrics"],input=station,text=True)
assert json.loads("["+out+"]") == [
    dict(address="02:00:00:00:00:01",signal=-58,tx=2882.3,rx=1441.2),
    dict(address="02:00:00:00:00:02",signal=None,tx=None,rx=None)]
print("PASS per-band width, peer rates, missing and invalid data")
