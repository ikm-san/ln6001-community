#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise satellite port changes offline, without touching host UCI or real links."""
from pathlib import Path
import subprocess
import tempfile


usr = Path(__file__).resolve().parents[1] / "package/ln6001-community/files/usr"
ports = (usr / "libexec/ln6001-mesh-ports").read_text()
ports = ports.replace("/sys/class/net", "net").replace("/etc/config/network", "config/network")
helpers = (usr / "libexec/ln6001-mesh-config").read_text()
recovery = helpers[helpers.index("purge_session() {"):helpers.index("rollback_pair() {")]
recovery += helpers[helpers.index("recover() {"):helpers.index("network_up() {")]
helpers = helpers[helpers.index("q() {"):helpers.index("clean_uci() {")]
wire = (usr / "libexec/ln6001-mesh-wire").read_text()
wire = wire.replace("/sys/class/net", "net").replace("/var/run/netns", "netns")

# Use a small line-based UCI fixture. Every write must target a private copy.
setup = r"""
set -eu
umask 077
dir=.
saved=saved
override=override
role=satellite
mkdir -p saved override config delta net/br-lan/brif/lan1 net/br-lan/brif/lan2 \
    net/br-lan/brif/lan3 net/br-leaf/brif/front0 net/lan1 net/lan3
echo satellite >saved/active
echo 0 >net/lan1/carrier
echo 0 >net/lan3/carrier
cat >stock <<'EOF'
network.@device[0].name=br-lan
network.@device[0].type=bridge
network.@device[0].ports=lan1 lan2 lan3
network.@device[0].stp=1
network.lan.device=br-lan
network.lan.ipaddr=192.168.7.1
network.lnwire.device=lan4
network.lnmesh.device=br-mesh
network.lnmesh.proto=static
network.lnleafbr.type=bridge
network.lnleafbr.name=br-leaf
network.lnleafbr.ipv6=0
network.lnleaf.device=br-leaf
network.lnleaf.proto=none
network.lnleaf.delegate=0
EOF
cp stock config/network
cat >config/firewall <<'EOF'
firewall.lnleaf.network=lnleaf
firewall.lnleaf.input=REJECT
firewall.lnleaf.forward=REJECT
firewall.lnleaf.output=REJECT
EOF
cat >config/dhcp <<'EOF'
dhcp.lan.interface=lan
dhcp.lan.ra=server
dhcp.lan.dhcpv4=server
EOF
uci() {
    local cfg=config key value cmd k v old
    while [ "$#" -gt 0 ]; do
        case "$1" in
            -q) shift;;
            -c) cfg=$2; shift 2;;
            -C|-t) shift 2;;
            *) break;;
        esac
    done
    cmd=$1
    key=${2%%=*}
    value=${2#*=}
    local file=$cfg/${key%%.*}
    case "$cmd" in
        get)
            while IFS='=' read -r k v; do
                if [ "$k" = "$key" ]; then echo "$v"; return 0; fi
            done <"$file"
            return 1;;
        show) cat "$file"; return;;
    esac
    [ "$cfg" != config ] || exit 90
    case "$cmd" in
        commit) [ ! -e failed-commit ]; return;;
        set|delete) ;;
        add_list)
            old=$(uci -c "$cfg" get "$key" || :)
            value="${old:+$old }$value";;
        del_list)
            old=$(uci -c "$cfg" get "$key")
            old=" $old "
            old="${old% *$value *} ${old#* $value }"
            value=${old# }; value=${value% };;
        *) exit 91;;
    esac
    {
        while IFS='=' read -r k v; do
            [ "$k" = "$key" ] || printf '%s=%s\n' "$k" "$v"
        done <"$file"
        if [ "$cmd" != delete ]; then printf '%s=%s\n' "$key" "$value"; fi
    } >"$file.next"
    mv "$file.next" "$file"
}
clean_uci() { [ ! -e dirty ]; }
abort_update() { :; }
ip() {
    case "$*" in
        '-o addr show dev br-leaf') if [ -e addressed ]; then echo address; fi;;
        "link set $radio_dev nomaster") rmdir "net/br-leaf/brif/$radio_dev";;
        "link set $radio_dev down") ;;
        "link del $radio_dev") rmdir "net/$radio_dev";;
        *) exit 92;;
    esac
}
sleep() {
    case "$fault" in
        cable) echo 1 >net/lan1/carrier;;
        edit) echo network.lan.metric=22 >>config/network;;
    esac
}
ubus() {
    [ "$*" = 'call network reload' ] || exit 93
    echo reload >>calls
    local src=br-lan dst=br-leaf p
    if [ "$(get network.lnleafbr.ln6001_ports)" != 1 ]; then src=br-leaf; dst=br-lan; fi
    for p in lan1 lan3; do
        if [ -d "net/$src/brif/$p" ]; then mv "net/$src/brif/$p" "net/$dst/brif/$p"; fi
        if [ "$dst" = br-leaf ] && [ "$p" = lan1 ]; then
            case "$fault" in
                partial) return 1;;
                delayed) return 0;;
                plug) echo 1 >net/lan1/carrier; return 1;;
            esac
        fi
    done
}
fault=
"""
cases = r"""
check_local() {
    [ "$(leaf_ports_state)" = local ]
    cmp -s stock config/network
    leaf_ports_safe
}
check_local
echo controller >saved/active
role=controller
leaf_ports_start
[ "$(leaf_ports_state)" = none ]
leaf_ports_can_leave
leaf_ports_restore unused
role=satellite
echo satellite >saved/active
for flag in request stopping dirty override/network override/dhcp override/firewall addressed failed-commit; do
    touch "$flag"
    leaf_ports_start
    rm "$flag"
    check_local
done
for p in lan1 lan3; do
    echo 1 >net/$p/carrier
    leaf_ports_start
    leaf_ports_can_leave
    echo 0 >net/$p/carrier
    check_local
done
fault=cable
leaf_ports_start
echo 0 >net/lan1/carrier
check_local
fault=edit
leaf_ports_start
[ "$(get network.lan.metric)" = 22 ]
cp stock config/network
fault=
for extra in 'network.extra=bridge-vlan' 'network.vpn.device=lan1.10' \
             'network.radio.device=br-lan.23' 'network.lnleafbr.ports=lan3' \
             'network.@device[0].vlan_filtering=1'; do
    echo "$extra" >>config/network
    leaf_ports_start
    [ "$(get 'network.@device[0].ports')" = 'lan1 lan2 lan3' ]
    cp stock config/network
done
echo dhcp.guest.interface=lnleaf >>config/dhcp
leaf_ports_start
check_local
sed -i '/guest/d' config/dhcp
sed -i 's/input=REJECT/input=ACCEPT/' config/firewall
leaf_ports_start
check_local
sed -i 's/input=ACCEPT/input=REJECT/' config/firewall
[ ! -e calls ]
echo "PASS deferred migration, active cables, private staging and custom networks"

for fault in partial delayed; do
    leaf_ports_start
    check_local
    [ "$(wc -l <calls)" -eq 2 ]
    rm calls
done
fault=
for proto in static none; do
    slot=1
    radio_dev=mesh-wifi
    if [ "$proto" = none ]; then slot=2; fi
    sed "s/lnmesh.proto=static/lnmesh.proto=$proto/" stock >config/network
    leaf_ports_start
    [ "$(leaf_ports_state)" = managed ]
    leaf_ports_safe
    [ "$(get 'network.@device[0].ports')" = lan2 ]
    [ "$(get network.lnleafbr.ports)" = 'lan1 lan3' ]
    [ "$(get network.lnleaf.proto):$(get network.lnleafbr.ipv6)" = none:0 ]
    [ "$(get network.lnwire.device):$(get network.lnmesh.proto)" = "lan4:$proto" ]
    [ "$(get network.lan.ipaddr)" = 192.168.7.1 ]
    [ -d net/br-lan/brif/lan2 ]
    echo network.wan.metric=17 >>config/network
    cp config/network expected-network
    echo 1 >net/lan1/carrier
    leaf_ports_start
    if leaf_ports_can_leave; then exit 11; fi
    echo 0 >net/lan1/carrier
    echo 1 >net/lan3/carrier
    if leaf_ports_can_leave; then exit 12; fi
    echo 0 >net/lan3/carrier
    [ "$(wc -l <calls)" -eq 1 ]
    mkdir net/br-leaf/brif/mesh-eth
    if [ "$slot" = 1 ]; then leaf_ports_safe; elif leaf_ports_safe; then exit 16; fi
    mkdir "net/br-leaf/brif/$radio_dev" "net/$radio_dev"
    if leaf_ports_safe; then exit 13; fi
    rmdir net/br-leaf/brif/mesh-eth
    leaf_ports_safe
    # A normal stop detaches the wireless path only.
    touch "$radio_owner"
    echo 1 >net/lan3/carrier
    drop_paths
    [ "$(leaf_ports_state)" = managed ]
    leaf_ports_safe
    if leaf_ports_can_leave; then exit 19; fi
    echo 0 >net/lan3/carrier
    mkdir "net/br-leaf/brif/$radio_dev" "net/$radio_dev"
    # A stale worker's surviving tunnel must be removed before rejoin.
    # LAN1 and LAN3 remain isolated from management throughout recovery.
    touch owner "$radio_owner"
    echo 1 >net/lan1/carrier
    recover
    [ ! -e "net/br-leaf/brif/$radio_dev" ] && [ ! -e "$radio_owner" ] || exit 17
    leaf_ports_start
    [ "$(leaf_ports_state)" = managed ]
    leaf_ports_safe
    if leaf_ports_can_leave; then exit 18; fi
    echo 0 >net/lan1/carrier
    [ "$(wc -l <calls)" -eq 1 ]
    mkdir net/br-leaf/brif/lan4
    if leaf_ports_safe; then exit 14; fi
    rmdir net/br-leaf/brif/lan4
    leaf_ports_can_leave
    mkdir -p restore/delta
    cp config/network restore/network
    leaf_ports_restore restore
    leaf_uci restore add_list 'network.@device[0].ports=lan4'
    [ "$(leaf_uci restore get 'network.@device[0].ports')" = 'lan1 lan2 lan3 lan4' ]
    [ "$(leaf_uci restore get network.wan.metric)" = 17 ]
    cmp -s expected-network config/network
    cp stock config/network
    ubus call network reload
    rm calls
    check_local
done
echo "PASS primary and additional satellites, crash recovery, leave, failover and rollback"

fault=plug
leaf_ports_start
[ "$(leaf_ports_state)" = unavailable ]
if leaf_ports_safe || leaf_ports_can_leave; then exit 15; fi
[ "$(wc -l <calls)" -eq 1 ]
echo "PASS no rollback onto a live cable and no forwarding after partial application"
"""

with tempfile.TemporaryDirectory() as temp:
    script = setup + helpers + ports + wire + recovery + cases
    subprocess.run(["sh", "-eu"], input=script.encode(), cwd=temp, check=True, timeout=80)
