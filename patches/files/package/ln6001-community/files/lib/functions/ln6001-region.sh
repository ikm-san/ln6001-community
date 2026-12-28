#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Resolve a factory certification region without changing the factory partition.
ln_region() {
    case "$1" in
        JP|jp) echo 'JP JP' ;;
        AU|au) echo 'AU AU' ;;
        US|us|FCC|fcc) echo 'US US' ;;
        CA|ca|IC|ic) echo 'CA CA' ;;
        EU|eu|CE|ce|UK|uk) echo 'EU GB' ;;
        AH|ah)
            case "$2" in
                HK) echo 'HK HK' ;;
                TW) echo 'TW TW' ;;
                *) echo 'SG SG' ;;
            esac ;;
        *) return 1 ;;
    esac
}

ln_identity() {
    tr '\000' '\n' | tr -d '\r' | awk -F= '
        $1 == "cert_region" { n++; if (NF == 2) v=$2 }
        END { if (n == 1 && v ~ /^[a-zA-Z][a-zA-Z][a-zA-Z]?$/) print v; else exit 1 }
    '
}

ln_board_ok() {
    (
        case "$2" in AH|AU|CA|EU|HK|JP|SG|TW|US) ;; *) exit 1 ;; esac
        [ -d "$1" ] && [ ! -L "$1" ] && [ "${1##*/}" = "$2" ] || exit 1
        [ -f "$3" ] && [ ! -L "$3" ] || exit 1
        # Bind the whole manifest to the selected factory SKU. A different
        # region can have a perfectly consistent checksum list of its own.
        [ -f "$1/SHA256SUMS" ] && [ ! -L "$1/SHA256SUMS" ] || exit 1
        digest="$(sha256sum "$1/SHA256SUMS")" || exit 1
        grep -Fqx "${digest%% *}  $2/SHA256SUMS" "$3" || exit 1
        cd "$1" || exit 1
        [ "$(wc -l < SHA256SUMS)" -eq 3 ] || exit 1
        for file in ath11k-board.bin ath11k-board-2.bin ath12k-board-2.bin; do
            [ -s "$file" ] && [ ! -L "$file" ] || exit 1
            sum="$(sha256sum "$file")" || exit 1
            grep -Fqx "$sum" SHA256SUMS || exit 1
        done
    )
}

ln_devinfo() {
    local attr part=""
    [ "$(cat /tmp/sysinfo/board_name)" = 'linksys,ln6001' ] || return 1
    for attr in /sys/class/block/mmcblk0p*/uevent; do
        grep -qx 'PARTNAME=devinfo' "$attr" || continue
        [ -z "$part" ] || return 1
        part="${attr%/uevent}"
        part="/dev/${part##*/}"
    done
    [ -b "$part" ] || return 1
    echo "$part"
}

ln_board_init() {
    local part factory sku country region source choice
    part="$(ln_devinfo)" || return 1
    factory="$(ln_identity < "$part")" || return 1
    region="$(uci -q get system.region.region 2>/dev/null || :)"
    choice="$(ln_region "$factory" "$region")" || return 1
    sku="${choice% *}"
    country="${choice#* }"
    source="/usr/share/ln6001/board-data/$sku"
    ln_board_ok "$source" "$sku" /usr/share/ln6001/board-sets.sha256 || return 1
    mkdir -m 0700 /tmp/ln6001-radio || return 1
    ln -s "$source" /tmp/ln6001-radio/boards || return 1
    printf '%s\n' "$country" > /tmp/ln6001-radio/country || return 1
    logger -t ln6001 "Verified Wi-Fi board set $sku, country $country"
}
