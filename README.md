# Mantis Scripts

**Scripts to debloat the Fire TV Stick 4K and replace its default Amazon launcher.**

These scripts apply reversible changes over ADB to the **Amazon Fire TV Stick 4K, first generation (`mantis` / `AFTMM`)**. Debloat disables selected Amazon packages; HOME replacement lets Android use an installed launcher of your choice instead of Amazon Home.

| Command | Changes | Root needed? |
| --- | --- | --- |
| `debloat` | Disables packages from a configurable list for user 0; retains APKs and app data | No |
| `home` | Replaces Amazon Home, installs the latest stable Aurora Store and hides Amazon Appstore, then configures Bootfix | Temporary root on every applied HOME deployment |

The commands run independently and have separate backup/restore commands. They default to **preview**; only `--apply` changes the device. Install and configure a native Android HOME launcher before replacing Amazon Home. Launcher installation is left to the user. Aurora Store is installed before Amazon Appstore is hidden; Bootfix is configured after verified HOME replacement. Use `--keep-amazon-appstore` to keep/show Amazon Appstore and skip Aurora installation.

## Typical setup

1. Install and configure your preferred HOME launcher.
2. Check the supported firmware below and inspect the device with `audit`.
3. Build GhostLock once, then apply `home` to disable Amazon Home. Press Home on the remote and choose your launcher if Android shows a chooser. An existing default is preserved.
4. Optionally apply `debloat` after reviewing its package list.

## Changes from the original script

Based on [Delitants/firetv-mantis-standalone](https://github.com/Delitants/firetv-mantis-standalone), with separate debloat and HOME commands, native launcher selection and no launcher-specific installation or layout changes. The GhostLock build includes a reclaim-marker lookup fix. See [the build guide](exploit/README.md) for source revisions and patches.

## Supported target

Only this exact target is supported by the current guards and root profile:

| Property | Required value |
| --- | --- |
| Device/model | `mantis` / `AFTMM` |
| Fire OS build | `NS6711` |
| Incremental | `0011644900484` |
| Fingerprint | `Amazon/mantis/mantis:6.0/NS6711/5908N:user/amz-p,release-keys` |
| Kernel / architecture | `4.4.120+` / `armv7l` |

This is not a 4K Max tool and is not a universal Fire OS 6 exploit. Other builds stop at the identity check. The USB root and HOME replacement path was successfully tested on this target. The new store-choice and automatic Bootfix integration have host-side tests; the combined deployment still needs a device test.

## Requirements

- Python 3.9+ and Android platform-tools (`adb`).
- Android SDK `aapt` for the Bootfix APK check: on PATH, via `ANDROID_HOME` / `ANDROID_SDK_ROOT` (build-tools 35.0.0), or supplied with `home --aapt PATH`.
- SDK `apksigner` for Aurora publisher verification, supplied with `--apksigner PATH` if it is not on PATH or in the configured SDK.
- Authorized USB ADB and a second network ADB connection to the same stick for temporary root. Ordinary non-root commands can use either connection.
- Install and configure your preferred launcher yourself before changing HOME. It must advertise Android's native `MAIN` + `HOME` intent. A normal TV app is not a HOME launcher.
- Keep the generated private backup directory. Restoring protected HOME changes requires temporary root again and may require a new boot before another exploit attempt.

## USB or Wi-Fi?

`--serial` is ADB's device identifier, not necessarily a USB serial number. Use the first column of `adb devices -l`: a USB identifier or, for network ADB, an address such as `192.0.2.10:5555`.

| Operation | USB ADB | Wi-Fi ADB |
| --- | --- | --- |
| Audit, previews, debloat and debloat restore | Yes | Yes |
| Applied HOME deployment and protected HOME restoration | Required as primary | Required as additional connection |
| Bootfix install/configuration and settings restoration | Yes | Yes |

For Wi-Fi, authorize network ADB on the stick, then connect:

```sh
adb connect DEVICE_IP:5555
adb devices -l
python3 scripts/mantis.py --serial DEVICE_IP:5555 audit
```

Examples use `ADB_SERIAL` for ordinary commands and `USB_SERIAL` for root. A USB row must be authorized (`device`) and include a `usb:` field in `adb devices -l`.

The temporary-root path uses the shell staging and invocation from the previously used deployment: USB as primary, network ADB as an additional checked connection to the same hardware serial. Wi-Fi-only root support and the Python root executor have been removed. The GhostLock reclaim-marker fix is retained. The USB root and HOME replacement path has been validated on the supported stick.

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

Use `--packages /absolute/path/list.txt` for your own list: one package name per line, with optional `#` comments. Core device services, stock Settings, Amazon Appstore and its marketplace receiver, the Amazon launcher package and Home-starter are protected from this command. In particular, it cannot change HOME accidentally.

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

For HOME deployment, build the exact temporary-root binary as described in [exploit/README.md](exploit/README.md), then run:

```sh
python3 scripts/mantis.py --serial USB_SERIAL home \
  --network-serial DEVICE_IP:5555 \
  --root-binary "$PWD/private-build/ghostlock_root" \
  --apply --output "$PWD/private-backups"
```

The operation requires an enabled third-party HOME launcher. By default it downloads and verifies the newest official stable Aurora release, installs it and confirms that it is launchable before running root. The root action disables Amazon `HomeActivity_vNext`, hides `com.amazon.firehomestarter` and hides Amazon Appstore. `--keep-amazon-appstore` skips Aurora download/installation and makes Amazon Appstore visible instead. No launcher package name is hardcoded. Press Home on the remote to use Android's native launcher choice. An existing default is preserved; the chooser appears only when Android has no default and multiple eligible activities. The script does not hardcode a launcher or clear preferences.

Optionally add `--launcher your.launcher.package/.HomeActivity` to explicitly select a default over ADB. Only this optional mode opens the app to check it before changing HOME. Every applied `home` run executes GhostLock, even if Amazon Home is already inactive; already-correct package/component states are left as they are. Bootfix runs only after the HOME result is verified. The Amazon launcher package stays installed so its Settings activities remain available. No other packages are debloated. Bootfix is then installed as a normal app and configured. Aurora is not version-pinned: the GitLab latest release is queried on each run, with the official signer and Android 7 compatibility checked before root. An incompatible or differently signed release stops deployment before Amazon Appstore is hidden.

Root runs only when applying `home`, or when `restore-home --apply` must restore protected package/component states. The following Bootfix step needs no root; audit, previews and debloat do not invoke GhostLock. The exploit is temporary and exec-only: no persistent root daemon, `su` installation, system-image patch or SELinux change is performed. Staged files are read back and hashed; the root profile is pinned. The script permits only one of its root attempts per boot and never retries the exploit automatically.

Restore a HOME backup:

```sh
python3 scripts/mantis.py --serial USB_SERIAL restore-home \
  --network-serial DEVICE_IP:5555 \
  --backup /absolute/path/to/home-RUN/backup.json \
  --root-binary "$PWD/private-build/ghostlock_root"
# Use the same ADB identifier as the original backup.
# Add --apply after reviewing the preview; reboot first if root already ran this boot.
```

New HOME backups include the previous Amazon Appstore visibility. Restoration returns it to that state; an installed Aurora APK is retained. Backups are bound to the device hardware serial, firmware and ADB serial. Use the same authorized ADB serial for recovery. If there was no resolved HOME before the change, the backup cannot recreate an Android chooser preference; select another valid installed launcher with `home` instead.

## Boot animation after replacing HOME

Replacing Amazon Home can leave the boot animation waiting for a Home-ready signal. The [mantis-bootfix helper by srbh-Testing](https://github.com/srbh-Testing/mantis-bootfix) addresses this delay and is installed/configured automatically **after successful HOME replacement**.

Before root, the script checks `aapt` and the APK. By default it uses the checksum-pinned APK from the Bootfix submodule, or downloads that same APK directly from its pinned upstream commit if the submodule is unavailable. No Bootfix binary is copied into this repository. Optional `--bootfix-apk /path/to/bootfix.apk` uses a trusted custom build instead. Existing accessibility services are preserved. If Fire OS does not retain BootService, the installer restores the prior accessibility settings and uses the built-in boot receiver, explicitly reporting `mode=boot-receiver`. Its registration, permission and readiness signal are checked; the next boot still needs a device test.

If Bootfix fails after HOME succeeds, the result is explicitly reported as partial success. HOME is not rolled back automatically; use `scripts/bootfix.py` to finish setup without another root attempt. The HOME backup records the nested Bootfix backup directory. A differently signed existing installation is not uninstalled automatically.

The source is referenced by the Git submodule `bootfix/upstream`. See [bootfix/README.md](bootfix/README.md) for source, build and standalone recovery details.

## User-app backup before a factory reset

See [USER-APPS.md](docs/USER-APPS.md) for saving original user APKs (including splits and signing certificates) and batch reinstalling them. Private app data and logins are not included; the scripts never perform a factory reset.

## Scope and recovery

Debloat and HOME have separate backups and restore commands. Neither operation requires the other. No third-party launcher is hardcoded or downloaded; Bootfix is obtained as described above. Review [RECOVERY.md](docs/RECOVERY.md) before applying protected changes. Do not delete your backups or run a second exploit attempt in a boot that already attempted root.

```sh
python3 -m unittest discover -s tests -v
```

The MIT license applies to these scripts. GhostLock and optional applications retain their own licenses. The Bootfix submodule has no upstream license declaration and is not covered by this repository's MIT license. No compiled root binary, launcher APK or user device backup is published by this fork.
