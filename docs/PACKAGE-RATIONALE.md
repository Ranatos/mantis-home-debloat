# Package rationale

`manifests/remove-user0.txt` is the default debloat candidate list. Its historical name does not mean uninstall: the command disables enabled packages for user 0 and records their previous state. Missing, hidden and already-disabled packages are skipped.

`manifests/preserve-core.txt`, the Amazon launcher and Home-starter are protected from debloat. No launcher APK is installed. OTA packages are protected from debloat; only the HOME root action hides them. The HOME root action hides Amazon Appstore only after Aurora was installed and verified; `--keep-amazon-appstore` keeps/shows it instead. Amazon Appstore and its marketplace receiver are protected from debloat.

HOME is a separate operation. It disables only `com.amazon.tv.launcher/.ui.HomeActivity_vNext`, hides `com.amazon.firehomestarter` and the three OTA updater packages, preserving the stock package and its Settings activities. The standard mode leaves launcher selection to Android; optional `--launcher` explicitly changes the native HOME preference.

After verified HOME replacement, Bootfix is automatically installed/configured as a normal app; it is not part of the debloat list.

Debloat journals each attempted mutation before applying it. Failure attempts to restore recorded original states, including an originally default state. Recovery does not indiscriminately enable packages that were already disabled before the operation.

The OTA package hidden states are backed up before HOME deployment. Root-action rollback and `restore-home` restore those states, without changing the packages’ enabled/disabled flags. Legacy HOME backups without OTA fields leave the updater state untouched.
