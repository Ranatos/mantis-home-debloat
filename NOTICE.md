# Notice

Amazon, Fire TV, Fire OS, and related product names are trademarks of their
respective owners. This independent project is not affiliated with or endorsed
by Amazon.

The Mantis root work is a patch against R0rt1z2/GhostLock commit
`2e73c256ff0205de6d08ea0996d15f4700e23fdc`, which credits CyberMeowfia,
IonStackQuest3, and gitchw/ghostlock-cve-2026-43499. The upstream checkout has
no explicit license grant. Its source is therefore not copied into this
repository, and this repository's MIT license does not apply to that upstream
source.

Bootfix is provided by srbh-Testing/mantis-bootfix. The source is referenced as
a pinned submodule, and the installer reads or downloads the original APK
from that pinned upstream revision. No Bootfix APK is bundled in the parent
repository. Upstream has no explicit license declaration; this repository's
MIT license does not apply to that upstream source or APK.

Aurora Store is downloaded directly from the latest official GitLab release.
The installer verifies its publisher certificate and Android compatibility;
it does not redistribute an Aurora APK or change its signature.
