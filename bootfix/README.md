# Mantis Bootfix integration

Original source: [srbh-Testing/mantis-bootfix](https://github.com/srbh-Testing/mantis-bootfix), pinned at `c6c0e097d5981cee322876b6d254a906345a2823` in the `upstream` Git submodule. Clone these scripts with `--recurse-submodules`, or run `git submodule update --init`.

Upstream currently declares **no license**. The submodule references its original repository; it is not relicensed under this repository's MIT license. Obtain permission/an appropriate upstream license before redistributing copied source or a compiled APK. No upstream APK is copied into this repository.

## What it does

Replacing Amazon HOME can leave the boot animation waiting for `bootanim.real_home_ready`. Bootfix observes the resolved HOME launcher's window through an accessibility service and writes that secure setting. A boot receiver schedules a five-second fallback alarm. It does not change your launcher, debloat packages or provide root.

The pinned upstream code falls back to Projectivy's package name when no HOME can be resolved. This is upstream behavior, not a launcher requirement imposed by these scripts; select your normal default launcher for reliable window detection. The alarm is an additional fallback. Exact boot duration is device dependent.

`WRITE_SECURE_SETTINGS` permits the readiness signal. Boot broadcasts start its boot handling; the accessibility service receives window-state events, with window-content retrieval disabled. Existing accessibility services are preserved when enabling Bootfix.

## Build locally

Requires JDK 17, Android SDK platform 35/build-tools 35.0.0, `zip`, and an existing signing key. Keep the same key for future updates. Unlike upstream CI, this build does not generate a different signing key on every run.

```sh
export BOOTFIX_STORE_PASSWORD='your-store-password'
export BOOTFIX_KEY_PASSWORD='your-key-password'
python3 scripts/build-bootfix.py --sdk /path/to/android-sdk \
  --keystore /private/path/bootfix.jks --alias bootfix
unset BOOTFIX_STORE_PASSWORD BOOTFIX_KEY_PASSWORD
```

Output: ignored `private-build/bootfix/bootfix.apk`. The source is unchanged from upstream. The legacy `upstream/bootfix.sh` is not installed or used.

## Automatic installation after HOME replacement

`mantis.py home --apply` checks the APK and `aapt` before root. After the HOME replacement succeeds it installs the APK, grants WRITE_SECURE_SETTINGS and enables BootService while retaining existing accessibility services. No separate Bootfix command is needed.

The default APK is taken from `upstream/bootfix.apk`, or downloaded directly from upstream commit `c6c0e097d5981cee322876b6d254a906345a2823` if the submodule is missing. Its SHA-256 is `b28d426a01784dc6b72cc94fa53e06a0b208ded617a17d5137763d8e288a711e`. The APK is referenced/downloaded from upstream, not bundled into the parent repository. `home --bootfix-apk PATH` selects a trusted custom build. Use `home --aapt PATH` if `aapt` is not on PATH or under the configured Android SDK.

A HOME success followed by a Bootfix failure is recorded separately. The standalone command below can complete Bootfix setup without running GhostLock again. Android signature conflicts are reported; the existing APK is not automatically removed.

## Standalone configuration or retry

Provide a trusted APK built locally or obtained directly from upstream. Preview first:

```sh
python3 scripts/bootfix.py --serial ADB_SERIAL \
  --aapt /path/to/android-sdk/build-tools/35.0.0/aapt \
  --apk /path/to/bootfix.apk
# Add --apply --output "$PWD/private-backups" to install and configure.
```

This grants the secure-settings permission, merges BootService into the enabled accessibility services, enables accessibility, and opens its signal activity once. It does not use temporary root or reboot. An existing installation with a different signing certificate is left intact: Android rejects the update instead of the script uninstalling it.

Restore the recorded secure settings and revoke the granted permission if it was not previously granted:

```sh
python3 scripts/bootfix.py --serial ADB_SERIAL \
  --restore /absolute/path/to/bootfix-RUN/backup.json
# Add --apply to restore. The APK remains installed.
```

Restoring replaces those three settings with the backup values, so review any accessibility changes made since that backup. The automatic integration has host-side tests; the combined HOME plus Bootfix flow has not yet been executed on a device. The original upstream APK previously worked on the tested Mantis stick.
