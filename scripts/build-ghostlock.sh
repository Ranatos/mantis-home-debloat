#!/bin/sh
# Shared pinned source/patch verification for the Linux and macOS host helpers.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
fail() { printf '%s\n' "$*" >&2; exit 1; }
[ "$#" -eq 2 ] || fail 'usage: scripts/build-ghostlock.sh NDK_PATH HOST_TAG'
ndk_dir=$1
case "$2" in linux-x86_64|darwin-x86_64) host_tag=$2 ;; *) fail 'Unsupported NDK host tag' ;; esac
CLANG_REL=toolchains/llvm/prebuilt/$host_tag/bin/armv7a-linux-androideabi24-clang
[ -x "$ndk_dir/$CLANG_REL" ] || fail 'NDK ARMv7 compiler missing'
BASE_COMMIT=2e73c256ff0205de6d08ea0996d15f4700e23fdc
PATCH=$ROOT/exploit/patches/0001-feat-add-exact-Mantis-exec-only-root-port.patch
PROFILE=profiles/mantis-NS6711-5908.conf
umask 077

ghostlock_dir=${MANTIS_GHOSTLOCK_DIR:-$ROOT/../GhostLock}
if [ ! -e "$ghostlock_dir" ]; then
  git clone --branch 4.4 https://github.com/R0rt1z2/GhostLock.git "$ghostlock_dir"
  git -C "$ghostlock_dir" checkout --detach "$BASE_COMMIT"
fi
[ -d "$ghostlock_dir" ] && [ ! -L "$ghostlock_dir" ] || fail "GhostLock path is invalid: $ghostlock_dir"
ghostlock_dir=$(CDPATH= cd -- "$ghostlock_dir" && pwd -P)
[ "$(git -C "$ghostlock_dir" rev-parse --show-toplevel 2>/dev/null)" = "$ghostlock_dir" ] ||
  fail 'GhostLock directory is not its own Git checkout'
[ -z "$(git -C "$ghostlock_dir" status --porcelain)" ] || fail 'GhostLock checkout has uncommitted changes; inspect it first'
head_commit=$(git -C "$ghostlock_dir" rev-parse HEAD)
if [ "$head_commit" = "$BASE_COMMIT" ]; then
  git -C "$ghostlock_dir" -c user.name='Mantis Local Build' \
    -c user.email='mantis-build@example.invalid' am "$PATCH"
else
  parent_commit=$(git -C "$ghostlock_dir" rev-parse HEAD^ 2>/dev/null || true)
  [ "$parent_commit" = "$BASE_COMMIT" ] &&
    [ "$(git -C "$ghostlock_dir" log -1 --format=%s)" = 'feat: add exact Mantis exec-only root port' ] ||
    fail 'GhostLock is not at the pinned base or its Mantis patch commit'
fi
cmp -s "$ROOT/exploit/profiles/mantis-NS6711-5908.conf" "$ghostlock_dir/$PROFILE" ||
  fail 'GhostLock Mantis profile differs from the pinned profile'
(
  cd "$ghostlock_dir"
  cat <<'EOF' | sha256sum -c - >/dev/null
6de598877792f9b6f25d66e6ecf9be030e86cb64231bd125e4bd91eb36ed1488  VERSION
178942ef517d3b0bb8392bc38a58d2e4c9b67a6ea6d5c605e19f5b9afd642a52  Makefile
163832e9f57528ba045a2465737c6a438e175b1a69feadab63fe056bb655dd1b  src/gl_root.c
978addde4fcf6627b12dc7e13c927c1c5a6b64f3f4a1dfdf2790d311bcc38b34  src/gl_profile.c
3a33e2e0b00f271cf0ec8902998fd660ae42f10b93daa74a5511bf35c9f99dd8  src/gl_profile.h
c3173a2179e97b75b9668c5f4708d427e0711189025cc769e3bc4f809ea1123c  src/gl_profiles_embedded.h
35ca8ec7a63ff91f26a48d003738cc2a74db5066b3e0a80ba5f48bad20b5f4d5  src/gl_reclaim.h
1ac2127f32117bb5a9b8176b5a1b3aae04070fe5843737a875ac5b25999e0fdb  profiles/mantis-NS6711-5908.conf
EOF
) || fail 'GhostLock source differs from the pinned Mantis patch'
mkdir -p "$ROOT/private-build"
chmod 700 "$ROOT/private-build"
build_dir=$(mktemp -d "$ROOT/private-build/source.XXXXXX")
git -C "$ghostlock_dir" archive HEAD | tar -xf - -C "$build_dir"
# Build the original Mantis port first. Patch 0002 is an optional comparison variant.
clang=$ndk_dir/$CLANG_REL
make -C "$build_dir" NDK="$ndk_dir" CC="$clang" API=24 OUTDIR=build-original
python3 "$ROOT/scripts/check-root-binary.py" "$build_dir/build-original/ghostlock_root"
cp "$build_dir/build-original/ghostlock_root" "$ROOT/private-build/ghostlock_root-original"

patch -d "$build_dir" -p1 < "$ROOT/exploit/patches/0002-local-reclaim-marker-fix.patch"
[ "$(sha256sum "$build_dir/src/gl_root.c" | awk '{print $1}')" = 9b787667d7c8d5007e7bdb09c5c71f554ba61e9b8f4c675254b258e00d1d14cd ] || fail 'Reclaim fix source hash mismatch'
make -C "$build_dir" NDK="$ndk_dir" CC="$clang" API=24 OUTDIR=build-reclaim-fix
python3 "$ROOT/scripts/check-root-binary.py" "$build_dir/build-reclaim-fix/ghostlock_root"
cp "$build_dir/build-reclaim-fix/ghostlock_root" "$ROOT/private-build/ghostlock_root-reclaim-fix"
# Keep the existing deployment command working, but default it to the original port.
cp "$ROOT/private-build/ghostlock_root-original" "$ROOT/private-build/ghostlock_root"
(
  cd "$ROOT/private-build"
  sha256sum ghostlock_root ghostlock_root-original ghostlock_root-reclaim-fix > ghostlock-variants.sha256
  sha256sum ghostlock_root > ghostlock_root.sha256
)
printf 'ROOT_VARIANT=original\nROOT_BINARY=%s\n' "$ROOT/private-build/ghostlock_root"
printf 'ROOT_BINARY_ORIGINAL=%s\n' "$ROOT/private-build/ghostlock_root-original"
printf 'ROOT_BINARY_RECLAIM_FIX=%s\n' "$ROOT/private-build/ghostlock_root-reclaim-fix"
printf '%s\n' 'ROOT_BUILD=PASS' 'HOST_SETUP=PASS'
