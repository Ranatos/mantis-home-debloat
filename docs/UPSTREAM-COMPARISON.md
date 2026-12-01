# Comparison with the original Mantis deployment

This fork is based on [Delitants/firetv-mantis-standalone](https://github.com/Delitants/firetv-mantis-standalone). Compared original source revision: [`a60766a620cf9d791d846d02aff2398b33821120`](https://github.com/Delitants/firetv-mantis-standalone/tree/a60766a620cf9d791d846d02aff2398b33821120).

The comparison below describes the original deployment workflow and this fork's current commands. It compares functionality rather than listing every renamed or removed source file.

## Retained

- Exact Mantis/AFTMM firmware, kernel, architecture and SELinux checks; USB primary plus network ADB identity checks for root.
- Original exec-only Mantis GhostLock port as the default. No persistent root or `su` installation. Patch 0002 is an explicitly selected alternative.
- Bounded ADB calls, staged-file readback/hash checks, one root attempt per boot and no automatic exploit retry.
- Stock Home activity disabling and Home-starter hiding, while retaining the Amazon launcher package and Settings activities.
- OTA blocking during `home --apply`: `pm hide --user 0` for `com.amazon.tv.forcedotaupdater.v2`, `com.amazon.device.software.ota` and `com.amazon.device.software.ota.override`, with readback, failure rollback and per-run restore states. Debloat cannot change these packages.
- Hiding the visible IMDb package `com.imdb.livingroom.firetv` during HOME, when present, with recorded-state rollback/restore.
- Reversible user-0 package disabling, with per-operation backups and rollback of attempted changes.

## Changed or omitted

| Original deployment | Current fork |
| --- | --- |
| One combined installation, layout, debloat, root and validation run | Independent `home` and `debloat` commands, plus matching restores; preview unless `--apply` is given |
| Installs pinned Wolf Launcher 0.1.9; requires Wolf as resolved HOME | Installs no launcher; requires an enabled native HOME launcher. Preserves native Android choice/default, or accepts explicit `--launcher` |
| Opens Wolf and edits Widgets, launcher/Prime/promotional tiles and duplicate Downloads tiles | No Wolf layout automation or launcher-specific tile manipulation |
| Installs pinned Aurora 4.8.4; always hides Amazon Appstore | Always downloads/verifies latest stable official Aurora before hiding Amazon Appstore; no option to keep Appstore during HOME replacement |
| Default debloat list has 27 packages, including `com.amazon.android.marketplace` | Original list except marketplace, plus the three shopping packages and Amazon recommendation consumer: 30 packages. Marketplace and Amazon Appstore are protected from debloat; HOME installs Aurora and controls Appstore visibility separately |
| Additionally disables installed Prime Video/shopping packages: `com.amazon.alexashopping`, `com.amazon.amazonvideo.livingroom`, `com.amazon.shoptv.client`, `com.amazon.shoptv.firetv.client` | The three shopping packages are included in debloat; Android TV Prime (`com.amazon.amazonvideo.livingroom`) is protected and retained. The preinstalled Fire TV Prime component (`com.amazon.firebat`) remains a debloat candidate |
| Explicit baseline preservation checks for TiviMate, WireGuard, Sweet TV, Wolf and Aurora | No launcher-specific preserved-app checks. These user apps are not in the default debloat list; Aurora and the selected launcher's availability have dedicated checks |
| Full preflight package audit with inventories/checksums; requires every package in the protected-core list to be enabled | Smaller `audit` and operation-specific backups. The protected-core list blocks debloat targets; there is no equivalent all-core-enabled preflight. Root checks stock launcher, Settings and Bluetooth package availability |
| Settings GUI navigation/focus tests before deployment and again after reboot | Omitted. Only explicit `--launcher` opens/checks that launcher; default native-choice mode does not navigate its UI |
| Automatic reboot, pre/post-reboot Wolf/Settings/Aurora focus checks, Wi-Fi/Bluetooth adapter and connection checks, remote-service process checks and screenshot capture | Omitted. Current operations check their recorded package/HOME results and USB/network identity; reboot, remote Home-button behavior, playback and connectivity after reboot are manual checks |
| Optional separate Settings-tile source/build instructions for Wolf; not installed by deployment | Not carried over as a separate tile project; a launcher can open stock device settings directly |
| Ubuntu/Debian host builder | Also provides macOS host setup, saved deployment-tool paths and two named GhostLock variants |
| No automatic Bootfix integration or user-app APK backup command | Adds Bootfix after verified HOME replacement, plus user-app base/split APK backup and batch reinstall |

## Restore boundaries

Restores return the states recorded immediately before a particular run; they are not firmware images or factory-reset recovery. HOME, debloat and Bootfix settings have separate backups. Installed Aurora/Bootfix APKs remain installed. Old HOME backups without OTA/IMDb state leave those unrecorded package states untouched. No workflow automatically converts an Android chooser into an invented previous default.

The original's video status was also a manual check: ADB focus alone cannot prove working video playback. Removing GUI automation does not turn playback into an automated test in this fork.

The default debloat list additionally disables `com.amazon.device.sale.service` so Fire OS stops filtering recommendation delivery and stripping artwork for custom launchers. A reboot and refreshed app recommendations are required.
