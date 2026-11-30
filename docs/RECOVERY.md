# Recovery

Keep authorized USB and network ADB connections for temporary-root recovery and the private backup directory. Use `scripts/mantis.py` for HOME and debloat recovery.

## Debloat

`restore-debloat --backup PATH` previews the saved package changes. Add `--apply` to restore exactly the initially enabled/default states recorded for this operation. Already-disabled packages were never included. This command does not modify HOME or launch a root exploit.

If ADB disappeared during an apply/rollback, reconnect the same authorized device and inspect the backup's status and entries. A recorded intent may have reached the device even if ADB timed out. Reapplying the recorded original states is intentional. An incomplete rollback is reported rather than presented as success.

## HOME

`restore-home --backup PATH` previews restoration of the original stock activity/Home-starter states and previous HOME preference. Add `--apply` and the exact `--root-binary` when protected changes must be reverted. The helper restores stock Home activity and Home-starter states, plus Amazon Appstore, IMDb and the three OTA updaters’ hidden states when recorded in the backup. Existing enabled/disabled flags are not changed. Older backups without OTA/IMDb fields leave those unrecorded states untouched. It does not remove the full Amazon launcher package, stock Settings or Aurora.

A fresh boot may be required before another temporary-root attempt. The driver will not retry root in the same boot. Do not delete its attempt marker to bypass this restriction. If the original resolver was a chooser instead of an actual HOME activity, select a valid installed launcher using `home`; the script does not invent a previous default.

On a root-action failure, inspect `root.log` for `ROOT_ROLLBACK=PASS` or `ROOT_ROLLBACK=FAIL`. On ADB loss/timeouts the actual device state can be uncertain; inspect it after reconnecting. The script never reboots a device to hide an incomplete rollback.

These backups restore package/component settings, not an erased or reflashed operating system. Factory reset/reflashing is not part of these scripts.

## Bootfix

The separate `scripts/bootfix.py --restore PATH` command previews restoring the three saved secure settings. Add `--apply` to restore and revoke WRITE_SECURE_SETTINGS if it was previously absent. The APK stays installed. Review later changes to accessibility services before restoring the old list. A different APK signing key is never worked around by automatic uninstall.

When HOME installs Bootfix automatically, its backup directory is nested below the HOME run under `bootfix/` and recorded in `backup.json`. `restore-home` restores HOME states; restore the Bootfix settings separately with `bootfix.py --restore` if required. A failure recorded as `home-complete-bootfix-failed` means the HOME replacement succeeded; finish Bootfix with its standalone command rather than repeating root.
