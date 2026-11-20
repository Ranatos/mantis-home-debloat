# Mantis Scripts

**Scripts to debloat the Fire TV Stick 4K and replace its default Amazon launcher.**

These scripts apply reversible changes over ADB to the **Amazon Fire TV Stick 4K, first generation (`mantis` / `AFTMM`)**. Debloat disables selected Amazon packages; HOME replacement lets Android use an installed launcher of your choice instead of Amazon Home.

| Command | Changes | Root needed? |
| --- | --- | --- |
| `debloat` | Disables packages from a configurable list for user 0; retains APKs and app data | No |
| `home` | Disables Amazon's Home activity and hides its Home-starter | Temporary root for the initial protected changes |

The commands run independently and have separate backup/restore commands. They default to **preview**; only `--apply` changes the device. Install and configure a native Android HOME launcher before replacing Amazon Home. No launcher or Aurora Store APK is bundled or installed automatically.

## Typical setup

1. Install and configure your preferred HOME launcher.
2. Check the supported firmware below and inspect the device with `audit`.
3. Build the **fixed GhostLock** tool once, then apply `home` to disable Amazon Home. Press Home on the remote and choose your launcher if Android shows a chooser. An existing default is preserved.
4. Optionally apply `debloat` after reviewing its package list.

### Where the root tool comes from

The build uses **the corrected GhostLock source**, not a downloaded prebuilt binary:

```text
GhostLock pinned upstream source
  → exact Mantis exec-only port (patch 0001)
  → reclaim-marker correction (patch 0002)
  → verify resulting source hash
  → compile private-build/ghostlock_root
  → deploy and run one temporary HOME action over USB ADB
```

Patch 0002 changes both reclaim-marker lookups from `find_fake_fops_word(..., ASHMEM_MISC_FOPS)` to `find_fake_fops_word(..., 0)`. See [the root build guide](exploit/README.md) for the pinned revision, patches and build instructions. The setup helper currently builds on **Ubuntu/Debian x86_64**; the Python device commands can run on other hosts with Python and ADB once a compatible binary is available. If you supply your own `--root-binary`, you are selecting that file; use the fixed build described here.

### Based on the original Mantis installer

This is a fork of [Delitants/firetv-mantis-standalone](https://github.com/Delitants/firetv-mantis-standalone). It retains the exact-device profile, Mantis root port, package lists and build foundations. The deployment controller was replaced with separate commands: no mandatory Wolf/Aurora installation, Wolf layout edits or combined debloat/HOME run.

## Supported target

Only this exact target is supported by the current guards and root profile:

| Property | Required value |
| --- | --- |
| Device/model | `mantis` / `AFTMM` |
| Fire OS build | `NS6711` |
| Incremental | `0011644900484` |
| Fingerprint | `Amazon/mantis/mantis:6.0/NS6711/5908N:user/amz-p,release-keys` |
| Kernel / architecture | `4.4.120+` / `armv7l` |

This is not a 4K Max tool and is not a universal Fire OS 6 exploit. Other builds stop at the identity check. The new launcher-neutral orchestration has host-side/mock tests; it has **not yet been tested end-to-end on a stick**. The underlying temporary-root/state changes were previously used on the exact target above.

## Requirements

- Python 3.9+ and Android platform-tools (`adb`).
- Authorized ADB connection. Wi-Fi works for ordinary commands; the temporary-root HOME action requires USB in this implementation.
- Install and configure your preferred launcher yourself before changing HOME. It must advertise Android's native `MAIN` + `HOME` intent. A normal TV app is not a HOME launcher.
- Keep the generated private backup directory. Restoring protected HOME changes requires temporary root again and may require a new boot before another exploit attempt.

## USB or Wi-Fi?

`--serial` is ADB's device identifier, not necessarily a USB serial number. Use the first column of `adb devices -l`: a USB identifier or, for network ADB, an address such as `192.0.2.1:5555`.

| Operation | USB ADB | Wi-Fi ADB |
| --- | --- | --- |
| Audit, previews, debloat and debloat restore | Yes | Yes |
| Initial HOME replacement / protected HOME restoration using temporary root | Required | Rejected by the script |
| Set another default after stock HOME is already inactive (`home --launcher ...`) | Yes | Yes |
| Bootfix install/configuration and settings restoration | Yes | Yes |

For Wi-Fi, authorize network ADB on the stick, then connect:

```sh
adb connect DEVICE_IP:5555
adb devices -l
python3 scripts/mantis.py --serial DEVICE_IP:5555 audit
```

Examples use `ADB_SERIAL` for either connection and `USB_SERIAL` only for a root action. Replace the placeholders with an actual entry from `adb devices -l`; USB entries must be authorized (`device`) and contain a `usb:` field.

The original combined deployment required **both USB and Wi-Fi ADB** to the same stick: USB was the primary transport for deployment/root, while network ADB was checked as an additional access path, including after reboot. These separated scripts do not require both at once. The USB restriction is an explicit guard inherited for the temporary-root workflow; it does not mean ordinary ADB commands or GhostLock's code inherently require a cable.

Backups also record the ADB identifier. Restore using the same identifier used to create the backup; a backup made over USB currently cannot be restored using an IP identifier, or vice versa.

## 1. Inspect the device

```sh
adb devices -l
python3 scripts/mantis.py --serial ADB_SERIAL audit
```

Use the authorized serial from `adb devices -l`. The audit displays installed HOME activities and the currently resolved HOME. Normally you do not need to supply a launcher component; `--launcher` is an optional way to choose the default over ADB.

## 2. Debloat independently

Preview the default package list:

```sh
python3 scripts/mantis.py --serial ADB_SERIAL debloat
```

Apply it with a private backup:

```sh
python3 scripts/mantis.py --serial ADB_SERIAL debloat \
  --apply --output "$PWD/private-backups"
```

This disables currently active packages from [`manifests/remove-user0.txt`](manifests/remove-user0.txt) for user 0 using ordinary ADB. It does not uninstall APKs or delete app data. Packages already absent, hidden or disabled are skipped. A failed step attempts to restore the journaled changes and reports any incomplete rollback.

Use `--packages /absolute/path/list.txt` for your own list: one package name per line, with optional `#` comments. Core device services, stock Settings, the Amazon launcher package and Home-starter are protected from this command. In particular, it cannot change HOME accidentally.

This command does not use root, hide the Appstore, alter OTA packages or apply the old optional list that removed Prime Video/shopping apps. Protected-package changes rejected by Fire OS cause failure and rollback, rather than silently invoking an exploit. Some selected packages can affect app behavior; review the preview and package list first.

Restore a debloat backup:

```sh
python3 scripts/mantis.py --serial ADB_SERIAL restore-debloat \
  --backup /absolute/path/to/debloat-RUN/backup.json
# Add --apply after reviewing the restore preview.
```

## 3. Change HOME independently

Install and configure whichever launcher you want, then preview:

```sh
python3 scripts/mantis.py --serial ADB_SERIAL home
```

For the first stock-HOME replacement, build the exact temporary-root binary as described in [exploit/README.md](exploit/README.md), then run:

```sh
python3 scripts/mantis.py --serial USB_SERIAL home \
  --root-binary "$PWD/private-build/ghostlock_root" \
  --apply --output "$PWD/private-backups"
```

The default operation requires at least one enabled third-party HOME launcher, then changes **only** the Amazon `HomeActivity_vNext` component and `com.amazon.firehomestarter`. Press Home on the remote to use Android's native launcher choice. An existing default is preserved; the chooser appears only when Android has no default and multiple eligible activities. The script does not hardcode a launcher or clear preferences.

Optionally add `--launcher your.launcher.package/.HomeActivity` to explicitly select a default over ADB. Only this optional mode opens the app to check it before changing HOME. If stock HOME is already inactive, changing the preference requires no root. The Amazon launcher package stays installed so its Settings activities remain available. No other packages are debloated and no apps are installed.

The exploit is temporary and exec-only: no persistent root daemon, `su` installation, system-image patch or SELinux change is performed. Staged files are read back and hashed; the root profile is pinned. The script permits only one of its root attempts per boot and never retries the exploit automatically.

Restore a HOME backup:

```sh
python3 scripts/mantis.py --serial ADB_SERIAL restore-home \
  --backup /absolute/path/to/home-RUN/backup.json \
  --root-binary "$PWD/private-build/ghostlock_root"
# Applying a protected restore needs USB_SERIAL, matching the original backup.
# Add --apply after reviewing the preview; reboot first if root already ran this boot.
```

Backups are bound to the device hardware serial, firmware and ADB serial. Use the same authorized ADB serial for recovery. If there was no resolved HOME before the change, the backup cannot recreate an Android chooser preference; select another valid installed launcher with `home` instead.

## Boot animation after replacing HOME

Replacing Amazon Home can leave the boot animation waiting for a Home-ready signal. The [mantis-bootfix helper by srbh-Testing](https://github.com/srbh-Testing/mantis-bootfix) addresses this delay. Its source is pinned as the Git submodule `bootfix/upstream`. Initialize it with `git submodule update --init`. See [bootfix/README.md](bootfix/README.md) for building, signing, installing and restoring the accessibility configuration. Bootfix is a separate command; neither HOME nor debloat installs or enables it automatically.

## Scope and recovery

Debloat and HOME have separate backups and restore commands. Neither operation requires the other. There is no hardcoded third-party launcher or APK download. Review [RECOVERY.md](docs/RECOVERY.md) before applying protected changes. Do not delete your backups or run a second exploit attempt in a boot that already attempted root.

```sh
python3 -m unittest discover -s tests -v
```

The MIT license applies to these scripts. GhostLock and optional applications retain their own licenses. The Bootfix submodule has no upstream license declaration and is not covered by this repository's MIT license. No compiled root binary, launcher APK or user device backup is published by this fork.
