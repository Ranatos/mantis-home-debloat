# Package rationale

`manifests/remove-user0.txt` is the default debloat candidate list. Its historical name does not mean uninstall: the command disables enabled packages for user 0 and records their previous state. Missing, hidden and already-disabled packages are skipped.

`manifests/preserve-core.txt`, the Amazon launcher and Home-starter are protected from debloat. No launcher APK is installed. OTA packages are protected from debloat; only the HOME root action hides them. The HOME root action always hides Amazon Appstore after Aurora was installed and verified; there is no keep-Appstore option. Restoration still returns the recorded pre-HOME visibility. Amazon Appstore and its marketplace receiver are protected from debloat.

HOME is a separate operation. It disables only `com.amazon.tv.launcher/.ui.HomeActivity_vNext`, hides `com.amazon.firehomestarter` and the three OTA updater packages, preserving the stock package and its Settings activities. The standard mode leaves launcher selection to Android; optional `--launcher` explicitly changes the native HOME preference.

After verified HOME replacement, Bootfix is automatically installed/configured as a normal app; it is not part of the debloat list.

Debloat journals each attempted mutation before applying it. Failure attempts to restore recorded original states, including an originally default state. Recovery does not indiscriminately enable packages that were already disabled before the operation.

The OTA package hidden states are backed up before HOME deployment. Root-action rollback and `restore-home` restore those states, without changing the packages’ enabled/disabled flags. Legacy HOME backups without OTA fields leave the updater state untouched.

The three shopping packages (`com.amazon.alexashopping`, `com.amazon.shoptv.client`, `com.amazon.shoptv.firetv.client`) are default debloat candidates and are skipped if absent. The preinstalled Fire TV Prime component (`com.amazon.firebat`) is also disabled by debloat. The separate Android TV Prime application (`com.amazon.amazonvideo.livingroom`) is protected, including installations through Aurora; it is not the phone/tablet package (`com.amazon.avod.thirdpartyclient`).

The visible IMDb app (`com.imdb.livingroom.firetv`) is hidden by the HOME root action when present, with per-run state backup, rollback and restoration. Its APK is retained. The separate legacy `com.amazon.imdb.tv.android.app` remains a normal debloat candidate. An old HOME backup without IMDb state leaves it untouched.

`com.amazon.device.sale.service` is included to stop the Fire OS recommendation consumer. The framework gives it preferential delivery and strips large icons/pictures after posting, preventing custom launchers from obtaining complete cards. Disabling it takes effect after a reboot because its listener runs in a shared persistent system process. This does not disable the Settings package or the Android TV Prime app.
