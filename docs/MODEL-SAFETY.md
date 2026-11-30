# Model and safety boundary

Mutations require the exact Mantis/AFTMM NS6711 target listed in the main README, the expected kernel and SELinux Enforcing. Other devices and firmware revisions are rejected.

Debloat uses ordinary ADB package disable states for user 0. It protects the stock launcher, Home-starter and the core preservation manifest. It does not invoke root, erase APKs or alter HOME.

The separate HOME command uses the pinned exec-only temporary-root profile on every applied deployment, including repeated runs. Its protected action changes the stock Home activity, Home-starter, Amazon Appstore visibility and the hidden states of all three OTA updater packages and the visible IMDb app when present. Previous OTA/IMDb states are recorded and restored with new HOME backups; older backups without those states leave them unchanged. Aurora must be installed and enabled before Amazon Appstore can be hidden. It leaves the stock launcher package, Settings, Bluetooth and system image intact. At least one third-party HOME launcher must already be available. A preferred HOME is set only when explicitly requested with `--launcher`.

Bootfix is automatically installed/configured after verified HOME replacement; a standalone command supports retry and recovery. It grants a secure-settings permission and attempts accessibility setup while preserving existing services. If activation is not retained, it restores the accessibility settings and uses the APK's built-in boot receiver, verifying its registration and readiness signal. It does not use root or change HOME.

Backups are private and device-bound. Only one root attempt per boot is allowed; no automatic reboot, persistent root daemon, SELinux change, bootloader operation or system-image patch is included. See RECOVERY.md for restoration limits.
