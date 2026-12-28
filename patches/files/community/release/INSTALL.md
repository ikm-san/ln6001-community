# Installing LN6001 Community Firmware 261228

The following steps cover a first installation from stock Linksys firmware
using LuCI 1.2.0.15. The factory image clears your settings.

For future updates from Community Firmware 261228, see
[Updating Community Firmware](#updating-community-firmware).

## Before flashing

1. Confirm the model and running version. Back up settings securely and
   record the active slot. Read the [recovery guide](ROLLBACK.md). Stop
   if you lack verified backups or serial recovery access.
2. Download the file ending in `-factory.bin` and `SHA256SUMS` from the
   [261228 release](https://github.com/ikm-san/ln6001-community/releases/tag/261228).
   Compare the file's SHA-256 checksum with its entry. Stop on a mismatch.
3. Have the factory administrator password ready. Disconnect WAN, connect
   a computer by Ethernet and keep the router on stable power.

## Flash through stock LuCI

1. Open **System → Backup / Flash Firmware** and upload the factory image.
2. **Clear Keep settings** before clicking **Continue**. Stock LuCI may
   select it by default. Leave **Force** off. Stop if validation fails.
3. Confirm the installation and wait for the router to restart. Do not
   interrupt power or upload the image again.

## First connection

After startup, check the wired client's default gateway and open LuCI
at the router's LAN address. Reopen the page manually if needed.

**Clean install.** Sign in as `root` using the unit's factory administrator
password for LuCI or SSH. Change it immediately. On some units the same
password also grants Wi-Fi access. A missing or invalid administrator
password leaves an otherwise blank root account locked. Use local console
recovery if you cannot sign in.

With valid factory Wi-Fi credentials and three fresh profiles, all bands
use the factory SSID and passphrase. The 2.4 and 5 GHz networks use
WPA2/WPA3 transition mode. The 6 GHz network requires WPA3 and protected
management frames. Invalid Wi-Fi credentials or incomplete profiles
leave the APs off.

Before reconnecting WAN, confirm boot acknowledgement and a zero boot
counter, sign in locally and review LAN, DHCP, firewall and Wi-Fi settings.
Confirm the factory region on all three radios. Leave channel restrictions
and radar protection in place. If startup fails, follow the
[recovery precautions](ROLLBACK.md).

## Updating Community Firmware

261228 is the first release. Starting with the next release, download
the new version’s `-sysupgrade.bin` and verify its SHA-256 checksum.
In LuCI, open **System → Backup / Flash Firmware**, select the file
and leave **Keep settings** checked. Leave **Force** off.
Confirm the update and wait for the router to restart.
