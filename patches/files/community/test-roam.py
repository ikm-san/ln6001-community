#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the actual roaming helper offline. All profiles and radios are synthetic."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
lib = root / "package/ln6001-community/files/usr/libexec"
config = (lib / "ln6001-mesh-config").read_text()
helper = (lib / "ln6001-mesh-roam").read_text()
helper = helper.replace("/sys/class/net/", "net/").replace("/etc/config/wireless", "wireless")
profile = config[config.index("valid() {"):config.index("eligible() {")]

# Keep every write in the test directory. Separate the private UCI delta,
# volatile override and persistent settings as in the service.
mock = r'''
set -eu
export LC_ALL=C
saved=saved
override=override
role=$(cat role)
if [ "$role" = controller ]; then clients=lan; else clients=lnleaf; fi
clean_uci() { [ ! -e editing ]; }
fronts_up() { [ ! -e booting ]; }
die() { echo "failed: $1" >&2; exit 7; }
get() { q get "$1"; }
q() {
    local field cmd entry item val name line prior path=db
    [ ! -f override/wireless ] || path=trial
    case "$1" in
        get)
            [ -f "$path/$2" ] || return 1
            IFS= read -r val <"$path/$2"
            printf '%s\n' "$val";;
        show)
            echo "$2=wifi-iface"
            for entry in "$path/$2".*; do
                IFS= read -r val <"$entry"
                printf "%s='%s'\n" "${entry##*/}" "$val"
            done;;
        changes) if [ -f changed ]; then echo change; fi;;
        revert) rm -f changed;;
        commit)
            [ "$2" = wireless ] && [ -s override/wireless ] || exit 8
            echo staged >>override/wireless
            rm -f changed;;
        delete)
            printf '%s\n' "$2" >>writes
            : >changed
            rm "$path/$2";;
        batch)
            while IFS= read -r line; do
                cmd=${line%% *}; item=${line#* }
                name=${item%%=*}; val=${item#*=}
                val=${val#\'}; val=${val%\'}
                printf '%s\n' "$name" >>writes
                : >changed
                field="$path/$name"
                case "$cmd" in
                    set) ;;
                    add_list)
                        if [ -f "$field" ]; then
                            IFS= read -r prior <"$field"
                            val="$prior $val"
                        fi;;
                    del_list)
                        IFS= read -r prior <"$field"
                        val=${prior#"$val "};;
                    *) exit 9;;
                esac
                printf '%s\n' "$val" >"$field"
            done;;
        *) echo "unexpected UCI operation" >&2; exit 9;;
    esac
}
uci() {
    [ "$1:$2:$3:$4:$5" = "-q:-c:restore:-t:restore/delta" ] || exit 9
    shift 5
    q "$@"
}
atomic() {
    if [ "$2" = override/wireless ]; then
        mkdir -p trial
        cp db/* trial/
    else
        [ "$2" = wireless ] && [ ! -f failcopy ] || return 1
        cp trial/* db/
    fi
    cp "$1" "$2"
}
abort_update() {
    echo rollback >>events
    rm -f changed updating before override/wireless
}
wifi() { [ "$1" = reload ]; echo reload >>events; [ ! -e failreload ]; }
sleep() { :; }
seq() { printf '1\n2\n'; }
hostapd_cli() {
    [ "$1:$3" = "-i:get_config" ] || exit 11
    if [ -f noft ]; then echo "key_mgmt=SAE"; return 0; fi
    case "$2" in
        front0|front1) echo 'key_mgmt=WPA-PSK FT-PSK FT-SAE WPA-PSK-SHA256 SAE';;
        front2) echo 'key_mgmt=FT-SAE SAE';;
        *) exit 11;;
    esac
}
ubus() {
    local n
    [ "$1:$2" = "-S:call" ] || exit 12
    case "$3" in hostapd.front[012]) n=${3#hostapd.front};; *) exit 12;; esac
    case "$4" in
        rrm_nr_get_own) cat "own$n";;
        rrm_nr_list) if [ -s "set$n" ]; then cat "set$n"; else echo '{"list":[]}'; fi;;
        rrm_nr_set) printf '%s\n' "$5" >"set$n"; echo "$n" >>ubus-log;;
        *) exit 12;;
    esac
}
jsonfilter() { python3 -B filter.py "$@"; }
'''
mock_filter = r'''
import json, sys
obj = json.load(sys.stdin)
assert sys.argv[1] == "-e"
expr = sys.argv[2]
if expr == "@.list[*][2]":
    for row in obj["list"]:
        print(row[2])
elif expr in ("@.value[1]", "@.value[2]"):
    print(obj["value"][int(expr[-2])])
else:
    raise AssertionError(expr)
'''


def digest(*parts):
    return hashlib.sha256(("".join(x + "\n" for x in parts)).encode()).hexdigest()


def report(unit, band):
    channel = ("5106", "8024", "8525")[band]
    width = ("000600", "022a00", "022700")[band]
    return f"02{unit:02x}334455{band:02x}6f091000{channel}0e0603{width}"


def write(path, value):
    path.write_bytes((value + "\n").encode())


def setup(path, role="controller", mesh="a" * 48, active=True):
    path.mkdir()
    for folder in ("db", "saved", "override", "restore/delta"):
        (path / folder).mkdir(parents=True)
    write(path / "role", role)
    write(path / ("saved/active" if active else "request"), role)
    write(path / "wireless", "original")
    write(path / "secret", "01" * 24 if role == "controller" else "02" * 24)
    write(path / "filter.py", mock_filter)
    write(path / "functions", mock + "\n" + profile + "\n" + helper)
    for field, value in dict(mode="ap" if role == "controller" else "sta",
                             network="lnmesh", mlo="1", encryption="sae",
                             ieee80211w="2", key=mesh).items():
        write(path / f"db/wireless.lnback.{field}", value)
    for i in range(3):
        ssid = 'Lab $x "AP"'
        values = dict(mode="ap", network="lan" if role == "controller" else "lnleaf",
                      device=f"radio{i}", ifname=f"front{i}", ssid=ssid, key="synthetic pass!",
                      encryption="sae" if i == 2 else "sae-mixed", disabled="0",
                      ieee80211w="2" if i == 2 else "1")
        for field, value in values.items():
            write(path / f"db/wireless.default_radio{i}.{field}", value)
        nr = report(1, i)
        mac = ":".join(nr[j:j+2] for j in range(0, 12, 2))
        (path / f"net/front{i}").mkdir(parents=True)
        write(path / f"net/front{i}/address", mac)
        write(path / f"own{i}", json.dumps({"value": [mac, ssid, nr]}))
    return path


def run(path, body):
    write(path / "exercise", ". ./functions\n" + body)
    result = subprocess.run(["sh", "exercise"], cwd=path, timeout=90,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert result.returncode == 0, (body, result.returncode, result.stderr.decode())
    assert not result.stdout and not result.stderr, "unexpected output"


def field(path, name, band=0):
    return path / f"db/wireless.default_radio{band}.{name}"


def read(path):
    return path.read_text().rstrip("\n")


with tempfile.TemporaryDirectory(prefix="roam74-") as folder:
    work = Path(folder)
    ap = setup(work / "ap", active=False)
    station = setup(work / "station", role="satellite", active=False)
    run(ap, "roam_stage\nmv request saved/active\nroam_stage\nroam_ready")
    run(station, """
echo 1 >db/wireless.default_radio0.disabled
roam_stage
test ! -f writes
echo 0 >db/wireless.default_radio0.disabled
roam_stage
mv request saved/active
""")
    ft = digest("LN6001 FT holders v1", "a"*48, 'Lab $x "AP"', "synthetic pass!")
    tag = digest("LN6001 neighbors v1", ft)
    md = digest("LN6001 FT domain v1", "a"*48, 'Lab $x "AP"')[:4]
    expected = dict(ieee80211r="1", ieee80211k="1", bss_transition="1",
                    ft_over_ds="0", ft_psk_generate_local="0", pmk_r1_push="0",
                    mobility_domain=md, r0kh="ff:ff:ff:ff:ff:ff,*," + ft,
                    r1kh="00:00:00:00:00:00,00:00:00:00:00:00," + ft,
                    ln6001_roam=f"{md}.{tag}")
    for device in (ap, station):
        for i in range(3):
            for option, value in expected.items():
                assert read(field(device, option, i)) == value, (i, option)
        assert sorted(read(device / "writes").splitlines()) == sorted(
            f"wireless.default_radio{i}.{name}" for i in range(3) for name in expected)
    other = setup(work / "other", mesh="b"*48)
    run(other, "roam_stage")
    assert read(field(other, "r0kh")) != expected["r0kh"]
    write(field(other, "key", 1), "new synthetic!")
    write(field(other, "ssid", 2), "Separate")
    run(other, "roam_stage")
    assert len({read(field(other, "r0kh", i)) for i in range(3)}) == 3
    assert read(field(other, "mobility_domain", 0)) == read(field(other, "mobility_domain", 1))
    print("PASS paired FT-SAE/PSK, profile isolation and idempotent client-only staging")

    standalone = setup(work / "standalone")
    run(standalone, """
rm saved/active
if roam_stage || roam_local; then exit 9; fi
roam_upgrade
echo controller >saved/active
echo invalid >db/wireless.lnback.key
if roam_stage || roam_local; then exit 9; fi
test ! -e writes
""")
    manual = setup(work / "manual")
    for band, name in enumerate(("ieee80211r", "nasid", "rrm_neighbor_report")):
        write(field(manual, name, band), "0")
    run(manual, "roam_stage\ntest ! -e writes\nroam_local >custom\nroam_neighbors")
    assert read(manual / "custom") == "-\n-\n-"
    assert not (manual / "ubus-log").exists()
    write(field(station, "ieee80211r"), "0")
    write(field(station, "r1kh", 1), expected["r1kh"] + " manual")
    write(field(station, "mobility_domain", 2), "1111")
    run(station, "roam_stage\nroam_restore restore")
    for i in range(3):
        left = {opt: read(field(station, opt, i)) for opt in expected if field(station, opt, i).exists()}
        assert left == ({"ieee80211r": "0"}, {"r1kh": "manual"}, {"mobility_domain": "1111"})[i]
        assert read(field(station, "key", i)) == "synthetic pass!"
    print("PASS standalone and invalid seed refusal, manual ownership and leave")

    old = setup(work / "old")
    run(old, """
touch editing
roam_upgrade
rm editing
touch booting
roam_upgrade
test ! -f events
rm booting
roam_upgrade
roam_upgrade
""")
    assert read(old / "events") == "reload"
    assert read(field(old, "r1kh")) == expected["r1kh"]
    for fail in ("failreload", "noft", "failcopy"):
        trial = setup(work / fail)
        run(trial, f"""
touch {fail}
if roam_upgrade; then exit 11; fi
roam_upgrade
test ! -f updating
test ! -f override/wireless
""")
        assert read(trial / "events") == "reload\nrollback"
        assert read(trial / "wireless") == "original"
        assert not field(trial, "r1kh").exists()
    print("PASS delayed legacy upgrade, failed reload, missing FT and persistence rollback")

    def frame(unit, signature=tag):
        return "".join(f"{signature} {report(unit, band)}\n" for band in range(3))

    for unit in range(2, 5):
        (ap / f"peer{unit}").write_bytes(frame(unit).encode())
    run(ap, """
rm -f changed
roam_local >outgoing
roam_valid outgoing
roam_neighbors peer2 peer3 peer4
roam_neighbors peer4 peer2 peer3
""")
    assert read(ap / "outgoing") + "\n" == frame(1)
    assert read(ap / "ubus-log").splitlines() == ["0", "1", "2"]

    def check_lists(units):
        for i in range(3):
            actual = json.loads(read(ap / f"set{i}"))["list"]
            expected_nr = sorted([["", "", report(unit, band)] for unit in units
                                  for band in range(3) if (unit, band) != (1, i)])
            assert sorted(actual) == expected_nr, (i, actual)

    check_lists(range(1, 5))
    (ap / "other").write_bytes(frame(4, "f"*64).encode())
    run(ap, "roam_neighbors peer2 peer2 other")
    check_lists([1, 2])
    run(ap, "roam_neighbors")
    check_lists([1])
    run(ap, "roam_neighbors outgoing")
    assert len(read(ap / "ubus-log").splitlines()) == 9
    print("PASS live same-profile neighbors, three peers, deduplication, no-op refresh, expiry")

    good = frame(2).encode()
    (ap / "wide").write_bytes(good.replace(b"8024", b"8124").replace(b"022a00", b"033200"))
    run(ap, "roam_valid wide")
    for op, width in [(b"8625", b"032f00"), (b"8925", b"001f00")]:
        (ap / "wide").write_bytes(good.replace(b"8525", op).replace(b"022700", width))
        run(ap, "roam_valid wide")
    bad = [good.replace(b"8024", b"8224"), good.replace(b"8525", b"8725"), good[:-1], good + b"\n", b"-\n-\n-\n-\n", b"\n", b"x" * 307, good + b"\x00",
           good.replace(b"02334455", b"zz334455", 1), good.replace(b"0202334455", b"0302334455", 1),
           good.replace(b"8024", b"8028"), good.replace(b"8525", b"8526"),
           good.replace(b"0603", b"0604"), good.replace(b"020233445501", b"020233445500"),
           good.replace(b"020233445501", b"000000000000"), good.replace(b" ", b"\t", 1),
           good.replace(b" ", b"  ", 1), b"not a frame\n$(touch pwn)\n-\n"]
    for n, invalid in enumerate(bad):
        assert invalid != good
        (ap / f"bad{n}").write_bytes(invalid)
    run(ap, """
for f in bad*; do if roam_valid "$f"; then echo "$f" >&2; exit 20; fi; done
if roam_neighbors peer2 bad0 || roam_neighbors peer2 peer3 peer4 peer2; then exit 21; fi
test ! -e pwn
echo 02:aa:bb:cc:dd:ee >net/front0/address
if roam_local >tmp; then exit 22; fi
test ! -s tmp
""")
    assert len(read(ap / "ubus-log").splitlines()) == 9
    print("PASS malformed report rejection, local identity mismatch and no partial updates")
