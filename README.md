# Mantis Home & Debloat

[Source](https://github.com/Ranatos/mantis-home-debloat/tree/main) · [Issues](https://github.com/Ranatos/mantis-home-debloat/issues)

**Replace Amazon Home with a launcher of your choice and optionally debloat a first-generation Fire TV Stick 4K.** HOME replacement and debloat are separate operations. No specific launcher is bundled or required. An example compatible launcher is [Modern Leanback](https://github.com/Ranatos/ModernLeanback).

Based on [Delitants/firetv-mantis-standalone](https://github.com/Delitants/firetv-mantis-standalone). This version separates its actions, removes Wolf Launcher installation and menu/layout automation, and keeps native Android launcher selection. Temporary root uses [R0rt1z2/GhostLock](https://github.com/R0rt1z2/GhostLock) with the original Mantis port by default and an optional reclaim-marker lookup variant. [srbh-Testing/mantis-bootfix](https://github.com/srbh-Testing/mantis-bootfix) supplies the helper that prevents the boot animation waiting for Amazon Home after replacement.

## What it does

| Command | Action | Root |
| --- | --- | --- |
| `audit` | Shows device identity, installed HOME activities and the current default | No |
| `home` | Disables Amazon's Home activity, hides Home-starter, the three OTA updaters and the visible IMDb app if present, installs Aurora Store and hides Amazon Appstore, then installs/configures Bootfix | Temporary root on every applied run |
| `debloat` | Disables selected packages for user 0; keeps their APKs and app data | No |
| `restore-home` / `restore-debloat` | Restores the states recorded before that particular operation | HOME restoration needs root if protected states must change |

`home` always installs the **latest stable official Aurora Store** before hiding Amazon Appstore. The download's package, publisher signature and Android 7 compatibility are checked before root. There is no option to keep Amazon Appstore during HOME replacement; Aurora is the provided replacement.

The HOME root action also blocks Fire OS OTA updates by hiding `com.amazon.tv.forcedotaupdater.v2`, `com.amazon.device.software.ota` and `com.amazon.device.software.ota.override` for user 0. It also hides `com.imdb.livingroom.firetv` when installed. Previous hidden states are backed up and restored by `restore-home`; their enabled/disabled states and APKs are retained. The Amazon launcher package stays installed so its Settings activities remain available. No system image is flashed, no permanent `su` is installed, and no launcher-specific layout is configured. Press Home to use Android's native launcher choice: a chooser appears when there is no existing default and multiple eligible launchers. The script preserves existing defaults unless you explicitly supply `--launcher`.

**Preview is the default. Only `--apply` changes the device.** `audit` is always read-only. Debloat does not replace HOME or hide the Appstore; its [package list](manifests/remove-user0.txt) protects the launcher, Settings, Appstore and marketplace services.

## Supported device and requirements

The current guards support only **Fire TV Stick 4K, first generation (`mantis` / `AFTMM`)**, build **NS6711 / 5908N**, incremental **`0011644900484`**, kernel **`4.4.120+`**, architecture **`armv7l`**. Required fingerprint: `Amazon/mantis/mantis:6.0/NS6711/5908N:user/amz-p,release-keys`. Other firmware/devices stop at the identity check; this is not for the 4K Max.

- Python 3.9+, `adb`, Android SDK `aapt` and `apksigner`.
- An installed, enabled third-party launcher that advertises Android's native `MAIN` + `HOME` intent.
- **HOME/root:** authorized USB ADB as primary connection **and** network ADB to the same stick. This is the retained USB-based root deployment path; Wi-Fi-only root is not supported.
- **Audit, debloat, Bootfix and APK backup/reinstall:** either USB or network ADB.
- macOS and Linux can run deployment. GhostLock build helpers are provided for **macOS (Intel/Apple Silicon)** and **Ubuntu/Debian x86_64**. They prepare/build on the computer without changing the stick.

The USB root/HOME path has been tested on this exact stick. The latest combined Aurora replacement and automatic Bootfix flow has host-side tests but still needs an end-to-end device test.

## Usage

Run these commands from the repository directory. Replace `USB_SERIAL` and `DEVICE_IP` with the values for your stick. For commands that do not need root, `--serial` may instead be `DEVICE_IP:5555`.

### 1. Prepare and inspect

Install/configure your preferred launcher first. Enable ADB debugging on the stick and authorize both connections:

```sh
adb connect DEVICE_IP:5555
adb devices -l
python3 scripts/mantis.py --serial USB_SERIAL audit
```

Build the GhostLock variants once using the helper for your computer:

```sh
# macOS: Xcode Command Line Tools, Python 3.9+ and JDK 17+ must be installed.
sh scripts/setup-macos-host.sh

# Ubuntu/Debian x86_64:
sh scripts/setup-linux-host.sh
```

Both helpers ask before downloading the pinned NDK and building the pinned/patched source. Linux also offers to install missing host tools. The macOS helper also prepares `adb`, `aapt` and `apksigner`: it reuses installed tools or offers to install Google SDK platform-tools/build-tools 35.0.0. SDK license prompts remain interactive. Their paths are saved privately, so subsequent Python commands need no extra tool-path flags or shell-profile changes. It does not install Homebrew packages. Output: `private-build/ghostlock_root` (original Mantis port) and `private-build/ghostlock_root-reclaim-fix`. No compiled root binary is published here. See [GhostLock build details](exploit/README.md).

Defaults are relative to the repository, regardless of your current working directory:

| Setting | Default | Manual override |
| --- | --- | --- |
| Root binary | `private-build/ghostlock_root` (original Mantis port) | `--root-binary PATH` |
| Backup directory | `private-backups/` (a separate directory for each run) | `--output DIRECTORY` |
| Root profile | Pinned Mantis NS6711 profile | `--root-profile PATH` |
| Debloat list | `manifests/remove-user0.txt` | `--packages PATH` |
| ADB / APK tools | Installed or host-setup tools | `--adb`, `--aapt`, `--apksigner` |

Device identifiers remain explicit: `--serial`, and for root also `--network-serial`. Restores require the specific backup file. Selecting a root binary does not compile it; run host setup first. Missing tools/binaries are reported rather than silently switching versions.

### 2. Replace Amazon Home

Preview, then apply:

```sh
python3 scripts/mantis.py --serial USB_SERIAL home

python3 scripts/mantis.py --serial USB_SERIAL home \
  --network-serial DEVICE_IP:5555 \
  --apply
```

This verifies/installs Aurora, runs the temporary-root HOME/OTA action, verifies the result and automatically configures Bootfix. Then press Home on the remote and select your launcher if prompted. It does not navigate through settings menus to rearrange or test the launcher's interface.

Optional `home` flags:

| Flag | Purpose |
| --- | --- |
| `--launcher package.name/.HomeActivity` | Explicitly select a HOME default over ADB; this mode opens it once to check it |
| `--aapt PATH` / `--apksigner PATH` | Supply SDK tools if not found on PATH or under `ANDROID_HOME` / `ANDROID_SDK_ROOT` (build-tools 35.0.0) |
| `--bootfix-apk PATH` | Use a trusted custom Bootfix APK instead of the pinned upstream APK |

Bootfix is installed as a normal app after HOME succeeds; it needs no root itself. Its APK is obtained from the pinned upstream submodule or downloaded from that same commit. If accessibility activation does not stick, the installer preserves prior accessibility settings and uses the APK's boot receiver instead. If Bootfix fails, HOME success is reported separately: finish Bootfix using the [standalone instructions](bootfix/README.md), without repeating root.

### Optional GhostLock fallback

Start with `private-build/ghostlock_root` (the original Mantis port). The host helpers also build `private-build/ghostlock_root-reclaim-fix`, which changes two reclaim-marker lookups from `ASHMEM_MISC_FOPS` to `0`.

This alternative was introduced after the original port reported:

```text
[write] reclaim socket=-1
[-] fops marker absent from every reclaim socket; holding reclaim
```

If that exact error occurs, reboot the stick before another root attempt, then add this argument to the same HOME command:

```sh
--root-binary "$PWD/private-build/ghostlock_root-reclaim-fix"
```

This is an experimental alternative, not a guaranteed fix. It previously succeeded on the tested stick, but later produced `preloaded read slot failed value=00000000 errno=0`; the original port subsequently passed a root diagnostic test. That later error is a different failure. There is no automatic fallback or retry. See [variant details](exploit/README.md#original-and-optional-reclaim-marker-variant).

### 3. Optionally debloat

```sh
python3 scripts/mantis.py --serial USB_SERIAL debloat
python3 scripts/mantis.py --serial USB_SERIAL debloat \
  --apply
```

The default list disables the preinstalled Fire TV Prime component (`com.amazon.firebat`) and the three shopping packages (`com.amazon.alexashopping`, `com.amazon.shoptv.client`, `com.amazon.shoptv.firetv.client`) when present. The separate Android TV Prime app (`com.amazon.amazonvideo.livingroom`, including Aurora installs) is protected and kept.

The default list also disables `com.amazon.device.sale.service`. On Fire OS 6, its system recommendation filter removes artwork and restricts delivery to other launchers. Reboot once after disabling it; existing stripped notifications must be republished by their apps. This service is restored by `restore-debloat` with the other recorded packages.

Review the preview first. Use `--packages /path/to/packages.txt` for a custom list (one package per line, `#` comments allowed). Debloat can affect app behavior. Failed operations attempt to roll back their recorded changes and report incomplete recovery.

## Restore and backups

Keep each generated backup directory outside the stick. These are **per-operation state backups, not full firmware or app-data backups**. A later run records the already-modified state. Use the same ADB identifier as the original backup.

```sh
python3 scripts/mantis.py --serial USB_SERIAL restore-debloat \
  --backup /path/to/debloat-RUN/backup.json

python3 scripts/mantis.py --serial USB_SERIAL restore-home \
  --network-serial DEVICE_IP:5555 \
  --backup /path/to/home-RUN/backup.json
```

These also preview first; add `--apply` to restore. **Only one root attempt is allowed per boot. Reboot before another attempt if root already ran or failed in that boot.** No automatic exploit retry or reboot is performed.

HOME restoration includes the recorded Amazon Appstore, IMDb and OTA-updater visibility in new backups. Older backups without OTA/IMDb fields leave those unrecorded states untouched. Installed Aurora/Bootfix APKs remain installed. Bootfix settings have their own nested backup and [restore command](bootfix/README.md). A backup cannot reconstruct a chooser preference when no HOME was resolved before the change. See [recovery details](docs/RECOVERY.md).

To save user-app APKs before a manual factory reset:

```sh
python3 scripts/user-apps.py --serial USB_SERIAL backup

python3 scripts/user-apps.py --serial USB_SERIAL restore \
  --manifest /path/to/user-apps-RUN/manifest.json
```

Restore previews first; add `--apply` to reinstall after resetting. Keep the whole backup directory. Base/split APKs and signatures are preserved, **not app data, logins or DRM licenses**. Restore APKs before HOME deployment, which may install a newer Aurora. Aurora updates require compatible package names/signatures; they are not guaranteed for Amazon-specific builds. See [user-app backup details](docs/USER-APPS.md). No script performs a factory reset.

## Differences from the original

See [the functional comparison](docs/UPSTREAM-COMPARISON.md) for all retained, changed and omitted deployment steps. In particular, Wolf setup and GUI checks, automatic reboot/post-reboot checks, the optional Android TV Prime removal is omitted. Shopping packages are included in debloat; visible IMDb hiding is retained in HOME. OTA blocking is retained in `home`, separately from debloat.

## Credits and license

The scripts retain the original project's MIT license. GhostLock and Bootfix retain their upstream terms; they are not relicensed by this fork. Bootfix source is referenced through `bootfix/upstream`; the parent repository does not bundle its APK. Root binaries, private backups and downloaded APK caches are excluded from publication. Source revisions and patches are documented in [the GhostLock guide](exploit/README.md), with further attribution in [NOTICE.md](NOTICE.md).
