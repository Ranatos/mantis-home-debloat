# Package rationale

`manifests/remove-user0.txt` is the default debloat candidate list. Its historical name does not mean uninstall: the command disables enabled packages for user 0 and records their previous state. Missing, hidden and already-disabled packages are skipped.

`manifests/preserve-core.txt`, the Amazon launcher and Home-starter are protected from debloat. No launcher APK is installed. OTA packages are not hidden. The HOME root action hides Amazon Appstore only after Aurora was installed and verified; `--keep-amazon-appstore` keeps/shows it instead. Amazon Appstore and its marketplace receiver are protected from debloat.

HOME is a separate operation. It disables only `com.amazon.tv.launcher/.ui.HomeActivity_vNext` and hides `com.amazon.firehomestarter`, preserving the stock package and its Settings activities. The standard mode leaves launcher selection to Android; optional `--launcher` explicitly changes the native HOME preference.

After verified HOME replacement, Bootfix is automatically installed/configured as a normal app; it is not part of the debloat list.

Debloat journals each attempted mutation before applying it. Failure attempts to restore recorded original states, including an originally default state. Recovery does not indiscriminately enable packages that were already disabled before the operation.
