# User-app APK backup and reinstall

This does not reset the device and does not back up private app data, logins, offline downloads or DRM licenses. It saves each user app's original base/split APKs, package/version, reported installer, SHA-256 checksums and signing certificate fingerprints. APKs are neither modified nor resigned.

## Before resetting

```sh
python3 scripts/user-apps.py --serial ADB_SERIAL backup
```

Backups default to the repository’s `private-backups/`; `--output`, `--aapt` and `--apksigner` can override the prepared defaults.

Keep the printed `manifest.json` and its whole directory outside the stick. Only a backup with `status: complete` and no errors is ready for reinstall. The actual factory reset remains a separate manual action. The backup is private and must not be uploaded to GitHub.

## After a manual factory reset

Complete device setup, authorize ADB again and reinstall the saved apps **before running HOME deployment**, which may install a newer Aurora version. Preview first:

```sh
python3 scripts/user-apps.py --serial ADB_SERIAL restore \
  --manifest /absolute/path/to/user-apps-RUN/manifest.json
# Add --apply to reinstall.
```

The command checks all APK checksums before its first installation. Split APKs use `adb install-multiple`; single APKs use `adb install -r`. It never uninstalls an existing app, permits downgrades, resigns an APK or spoofs its installer identity. Android rejects signature/version conflicts. App sign-ins and settings normally need configuration again.

## Aurora updates

Reinstalling an unchanged APK over ADB preserves its original signature. Aurora may offer Google Play updates where package name, signing certificate and compatible version match. Installing through Aurora is not sufficient to make incompatible signatures match. Amazon-specific packages (for example Fire TV's YouTube package) and locally signed launcher builds cannot be assumed to match Google Play. The manifest records `play_signature_match: not_checked`: it does not claim to have compared private Google Play downloads.

References: [ADB installation and split APKs](https://developer.android.com/tools/adb), [Android signing and update compatibility](https://developer.android.com/studio/publish/app-signing).
