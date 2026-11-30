#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
NDK_REVISION=30.0.16248370
NDK_URL=https://dl.google.com/android/repository/android-ndk-r30-darwin.dmg
# Google's published r30 macOS download size and SHA-1:
# https://developer.android.com/ndk/downloads
NDK_BYTES=1072970961
NDK_SHA1=48591224b6657f46eebbc9d95d4af09bbed8d107
CLANG_REL=toolchains/llvm/prebuilt/darwin-x86_64/bin/armv7a-linux-androideabi24-clang

fail() { printf '%s\n' "$*" >&2; exit 1; }
confirm() {
  printf '%s [y/N] ' "$1" >&2
  IFS= read -r answer || return 1
  case "$answer" in y|Y|yes|YES|Yes) return 0 ;; *) return 1 ;; esac
}
valid_ndk() {
  [ -d "$1" ] && [ ! -L "$1" ] &&
    [ -x "$1/$CLANG_REL" ] && [ -f "$1/source.properties" ] &&
    grep -Eq '^Pkg\.Revision[[:space:]]*=[[:space:]]*30[.]0[.]16248370[[:space:]]*$' "$1/source.properties"
}
if [ "${1:-}" = --help ] || [ "${1:-}" = -h ]; then
  printf '%s\n' 'usage: scripts/setup-macos-host.sh' \
    'Uses/downloads pinned Android NDK r30, then optionally builds both GhostLock variants on macOS (Intel or Apple Silicon).' \
    'Prepares adb/aapt/apksigner; requires Xcode Command Line Tools, Python 3.9+ and JDK 17+. Never runs deployment.' \
    'MANTIS_NDK_DIR selects an existing NDK; MANTIS_GHOSTLOCK_DIR selects a clean pinned source checkout.'
  exit 0
fi
[ "$#" -eq 0 ] || fail 'usage: scripts/setup-macos-host.sh'
[ "$(uname -s)" = Darwin ] || fail 'UNSUPPORTED_OS use setup-linux-host.sh on Ubuntu/Debian'
case "$(uname -m)" in x86_64|arm64) ;; *) fail 'UNSUPPORTED_ARCH expected Intel or Apple Silicon' ;; esac
xcode-select -p >/dev/null 2>&1 || fail 'Install Xcode Command Line Tools with: xcode-select --install; then rerun this script'
for tool in git curl make patch python3 shasum tar hdiutil ditto; do
  command -v "$tool" >/dev/null 2>&1 || fail "HOST_TOOL_MISSING: $tool"
done
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,9) else 1)' || fail 'Python 3.9+ is required'
python3 "$ROOT/scripts/setup-macos-sdk.py"
printf '%s\n' 'HOST_TOOLS=PASS'
umask 077
cache_root=${XDG_CACHE_HOME:-$HOME/Library/Caches}/firetv-mantis-standalone
ndk_dir=
if [ -n "${MANTIS_NDK_DIR:-}" ]; then
  valid_ndk "$MANTIS_NDK_DIR" || fail 'MANTIS_NDK_DIR must point to an extracted macOS NDK r30 (30.0.16248370)'
  ndk_dir=$(CDPATH= cd -- "$MANTIS_NDK_DIR" && pwd -P)
else
  for candidate in "$ROOT/../android-ndk-r30" \
    "$cache_root/android-ndk-r30" \
    "${ANDROID_SDK_ROOT:-${ANDROID_HOME:-$HOME/Library/Android/sdk}}/ndk/$NDK_REVISION"; do
    if valid_ndk "$candidate"; then
      ndk_dir=$(CDPATH= cd -- "$candidate" && pwd -P)
      break
    fi
  done
fi
stage=
mounted=0
cleanup() {
  if [ "$mounted" -eq 1 ]; then
    hdiutil detach "$stage/mount" -quiet || return 1
    mounted=0
  fi
  if [ -n "$stage" ]; then rm -rf "$stage"; fi
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
if [ -z "$ndk_dir" ]; then
  confirm 'Download Google Android NDK r30 (1.07 GB DMG, several GB extracted)?' || fail 'SETUP_CANCELLED=ndk'
  mkdir -p "$cache_root"
  [ ! -L "$cache_root" ] || fail 'NDK cache directory must not be a symlink'
  [ ! -e "$cache_root/android-ndk-r30" ] || fail 'NDK cache destination exists but is invalid; inspect it first'
  stage=$(mktemp -d "$cache_root/.ndk-stage.XXXXXX")
  archive=$stage/android-ndk-r30-darwin.dmg
  curl --fail --location --retry 3 --connect-timeout 15 --max-time 1800 \
    --output "$archive" "$NDK_URL"
  bytes=$(wc -c < "$archive" | tr -d '[:space:]')
  [ "$bytes" = "$NDK_BYTES" ] || fail "NDK download size mismatch: $bytes"
  digest=$(shasum -a 1 "$archive" | awk '{print $1}')
  [ "$digest" = "$NDK_SHA1" ] || fail 'NDK download checksum mismatch'
  mkdir "$stage/mount"
  hdiutil attach "$archive" -readonly -nobrowse -mountpoint "$stage/mount" -quiet
  mounted=1
  # Google's app bundle includes a build number (e.g. AndroidNDK16248370.app).
  # Select exactly one valid NDK; validate its revision and compiler, not its name.
  source_ndk=
  for candidate in "$stage/mount"/AndroidNDK*.app/Contents/NDK \
    "$stage/mount/android-ndk-r30" "$stage/mount"; do
    if valid_ndk "$candidate"; then
      [ -z "$source_ndk" ] || fail 'Downloaded DMG contains multiple matching NDKs'
      source_ndk=$candidate
    fi
  done
  [ -n "$source_ndk" ] || fail 'Downloaded DMG has no valid macOS NDK r30'
  ditto "$source_ndk" "$stage/android-ndk-r30"
  valid_ndk "$stage/android-ndk-r30" || fail 'Copied NDK compiler or revision is invalid'
  hdiutil detach "$stage/mount" -quiet
  mounted=0
  mv "$stage/android-ndk-r30" "$cache_root/android-ndk-r30"
  ndk_dir=$cache_root/android-ndk-r30
  cleanup
  stage=
fi
printf 'NDK_PATH=%s\n' "$ndk_dir"
if ! confirm 'Fetch/apply the pinned GhostLock source and build original plus optional reclaim-fix binaries?'; then
  printf '%s\n' 'ROOT_BUILD=SKIPPED' 'HOST_SETUP=PASS'
  exit 0
fi
# The unchanged upstream Makefile calls sha256sum, absent on stock macOS.
# Supply it only to this build; no system files or shell profile are modified.
mkdir -p "$ROOT/private-build"
stage=$(mktemp -d "$ROOT/private-build/macos-tools.XXXXXX")
cat > "$stage/sha256sum" <<'SH'
#!/bin/sh
exec shasum -a 256 "$@"
SH
chmod 700 "$stage/sha256sum"
PATH=$stage:$PATH
export PATH
sh "$ROOT/scripts/build-ghostlock.sh" "$ndk_dir" darwin-x86_64
