#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the installed AP guard and monitor with disposable peers, no network."""
from pathlib import Path
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HP = ROOT / "package/network/services/hostapd/files/hostapd.uc"
TRIAL = ROOT / "package/ln6001-community/files/usr/libexec/ln6001-mlo"
UCODE = ROOT / "staging_dir/hostpkg/bin/ucode"
A, B = "02:00:00:00:00:01", "02:00:00:00:00:02"


def ap_test(work):
    src = HP.read_text()
    start = src.index("function ln6001_hold_ap")
    end = src.index("\n}", start) + 2
    guard = src[start:end]
    handler = src[src.index("apsta_state: {"):]
    if not handler.index("if (ln6001_hold_ap(") < handler.index("iface.stop()"):
        raise ValueError("unexpected AP transition order")
    test = work / "ap.uc"
    test.write_text(r"""
let owner = '1234\n', board = 'linksys,ln6001\n';
let cmd = '/bin/sh\x00/usr/libexec/ln6001-mlo\x00';
let absent = '', isolation = '1';
function readfile(path) {
    if (path == '/sys/class/net/br-lnsai/brif/segai/isolated' ||
        path == '/sys/class/net/br-lnsiot/brif/segiot/isolated') return isolation;
    switch (path) {
    case '/var/run/ln6001-mlo/owner': return owner;
    case '/tmp/sysinfo/board_name': return board;
    case '/proc/1234/cmdline': return cmd;
    }
}
function access(path) {
    return (index(path, '/sys/class/net/br-leaf/brif/front') == 0 ||
        path == '/sys/class/net/br-mesh/brif/mlsta10' ||
        path == '/sys/class/net/br-lnvisit/brif/visit5' ||
        path == '/sys/class/net/br-lnsai/brif/segai' ||
        path == '/sys/class/net/br-lnsiot/brif/segiot') && index(path, absent) < 0;
}
""" + guard + r"""
let total = 0;
for (let pair in [['front1',36,5180],['front2',37,6135]]) {
    let cfg = {bss:[{ifname:pair[0]}], radio:{data:['country_code=JP'],channel:''+pair[1], frequency:pair[2], channel_follow:true}};
    let state = 'ENABLED';
    let freq = pair[2], csa = false;
    let iface = {state: () => state, csa_in_progress: () => csa,
        freq_running: () => freq ? {frequency:freq} : null};
    function check(want, args, previous) {
        total++;
        let got = ln6001_hold_ap(cfg, iface, previous ?? pair[2], args ?? {up:false});
        if (!!got != want) die('AP guard case ' + total);
    }
    absent = 'unrelated';
    check(true);
    // After enrollment the front AP may have started after the MLO station.
    if (!ln6001_hold_ap(cfg, iface, null, {up:false})) die('new AP with no cached frequency');
    total++;
    csa = true; check(false); csa = false;
    freq = 5580; check(false);
    freq = null; check(false); freq = pair[2];
    check(true, {up:true, no_link:true});
    check(false, {up:true});
    check(false, {up:true, no_link:true, frequency:5580});
    check(false, {up:false, frequency:5580});
    check(false, null, 5580);
    for (let phase in ['DISABLED','DFS','COUNTRY_UPDATE','ACS','UNINITIALIZED']) {
        state = phase; check(false);
    }
    state = 'ENABLED';
    absent = 'mlsta10'; check(false);
    absent = pair[0]; check(false);
    absent = 'unrelated';
    cfg.radio.data = ['country_code=US']; check(false); cfg.radio.data = ['country_code=JP'];
    board = 'other'; check(false); board = 'linksys,ln6001';
    owner = null; check(false);
    owner = '01234'; check(false);
    owner = '5678'; check(false);
    owner = '1234';
    let saved = cmd;
    cmd = '/usr/libexec/ln6001-mlo-old\x00'; check(false); cmd = saved;
    cfg.radio.channel_follow = false; check(false); cfg.radio.channel_follow = true;
    cfg.radio.frequency = 5580; check(false); cfg.radio.frequency = pair[2];
    cfg.radio.channel = 116; check(false); cfg.radio.channel = pair[1];
    cfg.bss[0].ifname = 'other'; check(false); cfg.bss[0].ifname = pair[0];
    for (let extra in ['visit5', 'segai', 'segiot']) {
        push(cfg.bss, {ifname:extra});
        check(pair[0] == 'front1');
        check(false, {up:true, frequency:pair[2]});
        absent = extra; check(false); absent = 'unrelated';
        state = 'DFS'; check(false); state = 'ENABLED';
    }
    isolation = '0'; check(false); isolation = '1';
    csa = true; check(false); csa = false;
    pop(cfg.bss);
    push(cfg.bss, {ifname:'segai'}); check(false);
    pop(cfg.bss);
    push(cfg.bss, {ifname:'extra'}); check(false);
}
print('PASS ',total,' fixed-channel client AP cases\n');
""")
    subprocess.run([UCODE, test], check=True)


    # Check the actual netifd setup branch and hostapd CSA guard together.
    wifi = (ROOT / "package/network/config/wifi-scripts/files-ucode/lib/netifd/wireless/mac80211.sh").read_text()
    start = wifi.index("if (iso == 'JP' && config.band == '5g'")
    block = wifi[start:wifi.index("\n\t}", start)].replace("system([", "check_radio([")
    widths = src[src.index("const CHWIDTH_FREQ_INFO_WIDTH"):src.index("function iface_freq_info(")]
    dfs = src[src.index("function iface_channel_is_dfs("):src.index("function iface_csa_check(")]
    test.write_text(widths + dfs + r"""
let blocked = false, role = 'satellite', limit = '';
let fs = {
    readfile: (p) => p == '/etc/ln6001-mesh/active' ? role : '',
    access: (p) => p == '/var/run/ln6001-mesh/limit' + limit
};
function check_radio(args) {
    if (index(args[2], 'mesh_160') < 0) die('missing DFS check');
    return blocked ? 1 : 0;
}
function setup(iso, config, configs) {
""" + block + r"""
}
for (let name in ['mlap10','front1','mlsta10','other']) {
    for (let unavailable in [false,true]) {
        blocked = unavailable;
        let config = {band:'5g', channel:'36', htmode:'EHT160'};
        setup('JP', config, [config, {ifname:name}]);
        let paired = name != 'other';
        if ((config.chanlist?.[0] == '36') != paired ||
            config.htmode != (paired && unavailable ? 'EHT80' : 'EHT160'))
            die('mesh width or channel constraint');
    }
}
blocked = false;
let checks = 0;
for (let mode in ['satellite','controller','off']) {
    role = mode;
    for (let flag in ['5','6','']) {
        limit = flag;
        for (let code in ['JP','US']) for (let iface in ['mlap10','mlsta10','front1','front2','other']) {
            for (let spec in [['5g',36,160,80,'5'],['6g',37,320,160,'6'],['5g',40,160],['6g',53,320],
                              ['5g',36,80],['6g',37,160],['6g',37,80],['2g',1,20]]) {
                let cfg = {band:spec[0],channel:spec[1],htmode:'EHT'+spec[2]};
                setup(code,cfg,[cfg,{ifname:iface}]);
                let capped = code == 'JP' && role == 'controller' && iface == 'mlap10' && limit && limit == spec[4];
                if (cfg.htmode != 'EHT'+(capped ? spec[3] : spec[2])) die('width cap scope');
                checks++;
            }
        }
    }
}
print('PASS ',checks,' runtime caps, role, region, primary channel and saved widths\n');
for (let pair in [[5180,1,false],[5180,2,true],[5260,1,true],[6135,2,false]]) {
    if (!!iface_channel_is_dfs({frequency:pair[0],data:['eht_oper_chwidth='+pair[1]]}) != pair[2])
        die('wrong DFS classification');
}
print('PASS 5 GHz mesh setup, non-occupancy fallback and wide CSA guard\n');
""")
    subprocess.run([UCODE, test], check=True)


def executable(path, body):
    path.write_text("#!/bin/sh\nset -eu\n" + body)
    path.chmod(0o700)


def station_test(work):
    # Redirect all device state to a private fixture before launching any shell.
    script = work / "trial"
    text = TRIAL.read_text()
    for path in ("/var/run/ln6001-mlo", "/var/run/ln6001-mesh/affiliates", "/tmp/ln6001-radio", "/tmp/sysinfo", "/etc/ln6001-mesh/active", "/proc/uptime",
                 "/sys/class/net", "/sys/kernel/debug"):
        text = text.replace(path, str(work) + path)
    text = text.replace("/usr/libexec/ln6001-mlo", str(script))
    (work / "var/run").mkdir(parents=True)
    executable(work / "chgrp", 'test "$1" = network\n')
    executable(script, text)
    for member in ("mlsta10", "front1", "front2"):
        (work / "sys/class/net" / ("br-mesh" if member=="mlsta10" else "br-leaf") / "brif" / member).mkdir(parents=True)
    for name, value in (("etc/ln6001-mesh/active", "satellite"), ("tmp/sysinfo/board_name", "linksys,ln6001"),
                        ("tmp/ln6001-radio/country", "JP"), ("proc/uptime", "100.0 0.0")):
        (work / name).parent.mkdir(parents=True, exist_ok=True)
        (work / name).write_text(value + "\n")
    dev = work / "sys/kernel/debug/ieee80211/wl0/netdev:mlsta10"
    links = dev / "stations/peer"
    for n in [0, 1]:
        (links / f"link-{n}").mkdir(parents=True)
    executable(work / "uci", r"""
case "$3" in
    prplmesh.config.enabled) if [ "$mode" = mesh ]; then echo 1; else echo 0; fi;;
    network.lnmesh.device) echo br-mesh;;
    wireless.lnback.mlo) echo 1;;
    wireless.lnback.ifname) echo mlsta10;;
    wireless.lnback.mode) echo sta;;
    wireless.lnback.encryption) echo sae;;
    wireless.default_radio1.device) echo radio1;;
    wireless.default_radio2.device) echo radio2;;
    wireless.default_radio?.mode) echo ap;;
    wireless.default_radio?.network) echo lnleaf;;
    wireless.radio1.channel) if [ "$mode" = dfs ]; then echo 116; else echo 36; fi;;
    wireless.radio2.channel) echo 37;;
    wireless.radio1.htmode) case "$mode" in wide5|cac|outage160|prolonged) echo EHT160;; invalid5) echo EHT320;; *) echo EHT80;; esac;;
    wireless.radio2.htmode) case "$mode" in wide6) echo EHT160;; full6) echo EHT320;; invalid6) echo HE160;; *) echo EHT80;; esac;;
    wireless.radio?.country) echo JP;;
    *) exit 1;;
esac
""")
    executable(work / "iw", r"""
[ "$1 $2 $3 $4" = 'dev mlsta10 station dump' ] || exit 1
case "$mode" in
    new5) n=3;;
    restarted) n=23;;
    new6) n=59;;
    ready5) n=60;;
    missing_age) exit 0;;
    invalid_age) n=unknown;;
    ambiguous_age) echo 'connected time: 50 seconds'; n=50;;
    *) n=60;;
esac
echo "connected time: $n seconds"
""")
    executable(work / "hostapd_cli", r"""
case "$mode:$(cat tick)" in
    cac:*|latecac:3) echo state=DFS;;
    nostatus:3) exit 1;;
    *) echo state=ENABLED;;
esac
""")
    executable(work / "wpa_cli", r"""
[ "$1" = -i ] && [ "$2" = mlsta10 ] || exit 1
shift 2
case "$1" in
    -a) exec /bin/sleep 12;;
    get) [ "$2" = freq_list ] && echo '5180 6135';;
    status)
        if [ "$mode" = prolonged ] && [ "$(cat tick)" -ge 2 ]; then echo wpa_state=DISCONNECTED; elif { [ "$mode" = outage ] || [ "$mode" = outage160 ]; } && [ "$(cat tick)" -ge 2 ]; then echo wpa_state=SCANNING; else echo wpa_state=COMPLETED; fi
        if [ "$mode" = insecure ]; then echo key_mgmt=WPA-PSK; else echo key_mgmt=SAE; fi;;
    scan) echo "$*" >>actions; echo OK;;
    bss)
        printf 'bssid=%s\nfreq=5180\nage=2\n' "$A"
        age=1
        case "$mode" in stale) age=42;; malformed) age=abc;; unknown) B=02:00:00:00:00:03;; esac
        printf 'bssid=%s\nfreq=6135\nage=%s\n' "$B" "$age";;
    list_networks) printf 'id\tssid\tbssid\tflags\n0\tmesh\tany\t[CURRENT]\n'
        if [ "$mode" = multiple ]; then printf '1\tother\tany\t\n'; fi;;
    disconnect) echo "$*" >>actions; if [ "$mode" = refused ]; then echo FAIL; else echo OK; fi;;
    reconnect) echo "$*" >>actions
        if [ "$mode" = retry_connect ] && [ "$(grep -cx reconnect actions)" = 1 ]; then echo FAIL; else echo OK; fi;;
    bss_flush|roam) echo "$*" >>actions; echo OK;;
    *) echo "unexpected $*" >>actions; exit 1;;
esac
""")
    executable(work / "sleep", r"""
if [ "$1" = 1 ] && [ "$(cat tick)" = 3 ]; then exit 0; fi
n=$(($(cat tick)+1))
echo "$n" >tick
if [ "$mode" = prolonged ]; then
    echo "$((100+2*n)).0 0.0" >proc/uptime
    if [ "$n" -gt 2 ]; then [ "$n" -le 9 ]; exit $?; fi
fi
case "$n" in
    1) ;;
    2)
        case "$mode" in
            full|solo5|solo6) ;;
            outage|outage160|prolonged) echo 0x0 >"$dev/active_links";;
            lost5|wide5|new6|cac|latecac|nostatus) rm "$links/link-0/addr"; echo 0x2 >"$dev/active_links";;
            partial) echo 0x1 >"$dev/active_links";;
            *) rm "$links/link-1/addr"; echo 0x1 >"$dev/active_links";;
        esac;;
    3) if [ "$mode" = spontaneous ]; then echo "$B" >"$links/link-1/addr"; echo 0x3 >"$dev/active_links"; fi;;
    4) if [ "$mode" != failed ]; then
           echo "$A" >"$links/link-0/addr"; echo "$B" >"$links/link-1/addr"; echo 0x3 >"$dev/active_links"
       fi;;
    *) exit 1;;
esac
""")
    modes = "full solo5 solo6 wrongpeer unpaired mesh dfs insecure outage outage160 prolonged partial unknown malformed stale spontaneous lost5 lost6 failed wide5 wide6 full6 invalid6 invalid5 cac new5 restarted new6 ready5 missing_age invalid_age ambiguous_age multiple refused retry_connect latecac nostatus".split()
    state = work / "var/run/ln6001-mesh"
    state.mkdir()
    (state / "affiliates").write_text(f"5180 {A}\n6135 {B}\n")
    retry_cases = {"full", "solo5", "solo6", "wrongpeer", "unpaired", "mesh", "insecure", "cac", "multiple", "refused", "retry_connect"}
    assert retry_cases <= set(modes)
    for mode in modes:
        (dev / "active_links").write_text("0x3\n")
        (links / "link-0/addr").write_text(A + "\n")
        (links / "link-1/addr").write_text(B + "\n")
        if mode in ("solo5","solo6"):
            (links / ("link-1" if mode=="solo5" else "link-0") / "addr").unlink()
            (dev / "active_links").write_text("0x1\n" if mode=="solo5" else "0x2\n")
        if mode=="wrongpeer":
            (links / "link-1/addr").write_text("02:00:00:00:00:09\n")
        (work / "etc/ln6001-mesh/active").write_text("controller\n" if mode == "unpaired" else "satellite\n")
        (work / "tick").write_text("0\n")
        (work / "actions").write_text("")
        env = dict(PATH=str(work) + ":/usr/bin:/bin", mode=mode, dev=str(dev), links=str(links), A=A, B=B)
        if mode in retry_cases:
            trial = subprocess.run([script, "retry-pair"], env=env, cwd=work, text=True, capture_output=True, timeout=4)
            actions = (work / "actions").read_text().splitlines()
            expected = ["disconnect", "reconnect"] if mode in ("full", "refused", "retry_connect") else []
            if mode == "retry_connect":
                expected.append("reconnect")
            if trial.returncode != int(mode != "full") or actions != expected:
                raise RuntimeError(("startup", mode, trial.returncode, actions, trial.stderr))
            (work / "actions").write_text("")
            (work / "tick").write_text("0\n")
        proc = subprocess.run([script], env=env, cwd=work, text=True, capture_output=True, timeout=8)
        actions = (work / "actions").read_text().splitlines()
        expected = []
        scan = "scan freq=6135" if mode in ("outage160", "prolonged", "wide5") else "scan freq=5180,6135"
        retry = scan.replace("scan ", "scan only_new=1 ")
        scan = scan.replace("scan ", "scan TYPE=ONLY ")
        if mode == "prolonged":
            # Poll at +0,2,4,6,8,10,12,14. Fast retries end after +4.
            expected = [retry] * 4
        if mode in ("outage", "outage160"):
            expected = [retry]
        if mode in ("stale", "unknown", "malformed", "spontaneous", "new5", "restarted", "new6", "missing_age", "invalid_age", "ambiguous_age", "multiple", "latecac", "nostatus"):
            expected = [scan]
        if mode in ("lost5", "lost6", "failed", "solo5", "solo6", "wide6", "full6", "wide5", "ready5", "refused"):
            expected = [scan, "disconnect", "reconnect"]
        if mode == "retry_connect":
            expected = [scan, "disconnect", "reconnect", "reconnect"]
        rc = int(mode in ("unpaired", "wrongpeer", "mesh", "dfs", "insecure", "invalid5", "invalid6"))
        if proc.returncode != rc or actions != expected or (work / "var/run/ln6001-mlo").exists():
            raise RuntimeError((mode, proc.returncode, actions, proc.stdout, proc.stderr))
    state = work / "var/run/ln6001-mlo"
    state.mkdir()
    (state / "owner").write_text(str(os.getpid()))
    env["LN6001_MLO_PID"] = str(os.getpid())
    for iface, event, expected in [("other","DISCONNECTED",[]), ("mlsta10","CONNECTED",[]),
                                  ("mlsta10","DISCONNECTED",["bss_flush 0"])]:
        (work / "actions").write_text("")
        subprocess.run([script, iface, event], env=env, check=True, cwd=work, timeout=3)
        if (work / "actions").read_text().splitlines() != expected:
            raise RuntimeError("unexpected cache operation")
    print(f"PASS {len(modes)+len(retry_cases)+3} backhaul recovery and cache cases")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="mlo-") as temp:
        ap_test(Path(temp))
        station_test(Path(temp))
