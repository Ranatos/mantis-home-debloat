# Mantis: debloat and HOME setup

Launcher-neutral tools for **Fire TV Stick 4K, first generation (`mantis` / `AFTMM`)**. Debloating and replacing stock HOME are independent operations. Debloat and HOME do not download or install any APK. An optional, independent Bootfix command installs only the APK you explicitly supply.

Based on [Delitants/firetv-mantis-standalone](https://github.com/Delitants/firetv-mantis-standalone). This fork keeps the exact-build checks and temporary-root approach, incorporates the device-state/USB fixes used locally, and replaces the combined Wolf deployment with separate commands.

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
- Authorized ADB connection; **USB ADB is required when using temporary root**.
- Install and configure your preferred launcher yourself before changing HOME. It must advertise Android's native `MAIN` + `HOME` intent. A normal TV app is not a HOME launcher.
- Keep the generated private backup directory. Restoring protected HOME changes requires temporary root again and may require a new boot before another exploit attempt.

All commands default to **preview**. Only `--apply` changes device state. There are no menu-clicking tests and no automatic reboots.

## 1. Inspect the device

```sh
adb devices -l
python3 scripts/mantis.py --serial USB_SERIAL audit
```

Use the authorized serial from `adb devices -l`. The audit displays installed HOME activities and the currently resolved HOME. Supply the exact component for your chosen launcher, for example `your.launcher.package/.HomeActivity`; do not copy this placeholder literally.

## 2. Debloat independently

Preview the default package list:

```sh
python3 scripts/mantis.py --serial USB_SERIAL debloat
```

Apply it with a private backup:

```sh
python3 scripts/mantis.py --serial USB_SERIAL debloat \
  --apply --output "$PWD/private-backups"
```

This disables currently active packages from [`manifests/remove-user0.txt`](manifests/remove-user0.txt) for user 0 using ordinary ADB. It does not uninstall APKs or delete app data. Packages already absent, hidden or disabled are skipped. A failed step attempts to restore the journaled changes and reports any incomplete rollback.

Use `--packages /absolute/path/list.txt` for your own list: one package name per line, with optional `#` comments. Core device services, stock Settings, the Amazon launcher package and Home-starter are protected from this command. In particular, it cannot change HOME accidentally.

This command does not use root, hide the Appstore, alter OTA packages or apply the old optional list that removed Prime Video/shopping apps. Protected-package changes rejected by Fire OS cause failure and rollback, rather than silently invoking an exploit. Some selected packages can affect app behavior; review the preview and package list first.

Restore a debloat backup:

```sh
python3 scripts/mantis.py --serial USB_SERIAL restore-debloat \
  --backup /absolute/path/to/debloat-RUN/backup.json
# Add --apply after reviewing the restore preview.
```

## 3. Change HOME independently

Install and configure whichever launcher you want, then preview:

```sh
python3 scripts/mantis.py --serial USB_SERIAL home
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
python3 scripts/mantis.py --serial USB_SERIAL restore-home \
  --backup /absolute/path/to/home-RUN/backup.json \
  --root-binary "$PWD/private-build/ghostlock_root"
# Add --apply after reviewing the preview; reboot first if a root attempt already ran this boot.
```

Backups are bound to the device hardware serial, firmware and ADB serial. Use the same authorized ADB serial for recovery. If there was no resolved HOME before the change, the backup cannot recreate an Android chooser preference; select another valid installed launcher with `home` instead.

## 4. Bootfix independently (optional)

The original [mantis-bootfix](https://github.com/srbh-Testing/mantis-bootfix) source is pinned as the Git submodule `bootfix/upstream`. Initialize it with `git submodule update --init`. See [bootfix/README.md](bootfix/README.md) for building, signing, installing and restoring the accessibility configuration. Bootfix is a separate command; neither HOME nor debloat installs or enables it automatically.

## Scope and recovery

Debloat and HOME have separate backups and restore commands. Neither operation requires the other. There is no hardcoded third-party launcher or APK download. Review [RECOVERY.md](docs/RECOVERY.md) before applying protected changes. Do not delete your backups or run a second exploit attempt in a boot that already attempted root.

```sh
python3 -m unittest discover -s tests -v
```

The MIT license applies to this toolkit. GhostLock and optional applications retain their own licenses. The Bootfix submodule has no upstream license declaration and is not covered by this toolkit's MIT license. No compiled root binary, launcher APK or user device backup is published by this fork.
