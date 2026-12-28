# LN6001 Community Firmware 261228 recovery

**Prepare before installing.** The LN6001 has two operating system slots.
An update targets the inactive slot. Another update can overwrite the
previous system. Automatic recovery after a failed boot or power loss
has not been established for version 261228.

## What to save

Keep a protected offline backup of both systems, boot records, selectors,
factory data and settings from this device. Record the original slot
number and the SHA-256 hashes of its entire kernel and root volumes
after shutdown, with the volumes unmounted. An image download checksum
cannot substitute for these measurements. Have a working serial console
and a separately tested recovery environment ready.

## If startup or selection fails

Keep power connected. Save the serial log. If the updater stops in RAM
after a selector error, do not reboot, force a retry or start another
installation. The selection records are written separately and may
disagree. Have the supervisor inspect the boot state first.

Returning to stock after installing version 261228 has not been tested.
The following steps require a verified recovery environment and serial access.

1. In qualified recovery RAM, confirm the model, unmounted storage,
   saved slot, boot records, boot counter and matching Wi-Fi partitions.
2. Compare both original volumes with the offline hashes. Stop on any
   mismatch. A boot since the backup can change the writable volume.
   Investigate before accepting a new reference.
3. The RAM-only `ln6001_rollback` helper requires the original slot
   number and both saved hashes. It changes boot selection without
   rewriting either operating system. Leave factory and Wi-Fi data intact.
4. Under serial supervision, verify the selected system starts,
   acknowledges boot and clears the counter. Check wired login and
   settings against the backup before reconnecting WAN.

See the [earlier trial results](../QUALIFICATION.md) and
[installation guide](INSTALL.md).
