#!/bin/sh
# Root transport/staging adapted from the previously used resume-root.sh.
# Scope is supplied by the launcher-neutral HOME action; no app install/debloat/GUI QA.
set -eu
HERE=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
. "$HERE/adb-transport.sh"
ADB=adb
SERIAL=
NETWORK_SERIAL=
ROOT_BINARY=
ROOT_PROFILE=
ACTION_SCRIPT=
RUN_DIR=
while [ "$#" -gt 0 ]; do
  case "$1" in
    --adb) ADB=$2; shift 2 ;;
    --serial) SERIAL=$2; shift 2 ;;
    --network-serial) NETWORK_SERIAL=$2; shift 2 ;;
    --root-binary) ROOT_BINARY=$2; shift 2 ;;
    --root-profile) ROOT_PROFILE=$2; shift 2 ;;
    --action-script) ACTION_SCRIPT=$2; shift 2 ;;
    --run-dir) RUN_DIR=$2; shift 2 ;;
    *) printf 'Unknown root transport option: %s\n' "$1" >&2; exit 64 ;;
  esac
done
[ -n "$SERIAL" ] && [ -n "$NETWORK_SERIAL" ] && [ -n "$RUN_DIR" ] || {
  printf '%s\n' 'USB --serial, --network-serial and --run-dir are required' >&2; exit 64;
}
[ -d "$RUN_DIR" ] && [ ! -L "$RUN_DIR" ] || exit 64
for file in "$ROOT_BINARY" "$ROOT_PROFILE" "$ACTION_SCRIPT"; do
  [ -f "$file" ] && [ ! -L "$file" ] || { printf 'Invalid root input: %s\n' "$file" >&2; exit 64; }
done
LOG=$RUN_DIR/deploy.log
exec 3>&1 4>&2
exec >"$LOG" 2>&1
trap 'status=$?; exec 1>&3 2>&4; printf "DEPLOY_LOG=%s\n" "$LOG"; exit "$status"' EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
printf 'DEPLOY_LOG=%s\n' "$LOG" >&3
REQUIRE_TCP_ADB=yes
announce_phase() { printf 'PHASE=%s\n' "$1"; printf 'PHASE=%s\n' "$1" >&3; }
adb_cmd() { python3 "$HERE/run-bounded.py" 180 "$ADB" -s "$SERIAL" "$@" < /dev/null; }
adb_shell() { adb_cmd shell "$@"; }
network_adb_cmd() { python3 "$HERE/run-bounded.py" 180 "$ADB" -s "$NETWORK_SERIAL" "$@" < /dev/null; }
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}'
  else shasum -a 256 "$1" | awk '{print $1}'; fi
}
md5_file() {
  if command -v md5sum >/dev/null 2>&1; then md5sum "$1" | awk '{print $1}'
  else md5 -q "$1"; fi
}
expect_prop() {
  actual=$(adb_shell getprop "$1" | tr -d '\r') || fail "cannot read $1"
  [ "$actual" = "$2" ] || fail "target $1 expected=$2 actual=$actual"
}
target_gate() {
  require_usb_primary "$ADB" "$SERIAL" "$NETWORK_SERIAL" || fail 'USB primary transport is required'
  [ "$(adb_cmd get-state | tr -d '\r')" = device ] || fail 'USB ADB transport is unavailable'
  [ "$(network_adb_cmd get-state | tr -d '\r')" = device ] || fail 'network ADB transport is unavailable'
  expect_prop ro.product.manufacturer Amazon
  expect_prop ro.product.model AFTMM
  expect_prop ro.product.device mantis
  expect_prop ro.build.id NS6711
  expect_prop ro.build.version.incremental 0011644900484
  expect_prop ro.build.fingerprint 'Amazon/mantis/mantis:6.0/NS6711/5908N:user/amz-p,release-keys'
  [ "$(adb_shell uname -r | tr -d '\r')" = '4.4.120+' ] || fail 'kernel release mismatch'
  [ "$(adb_shell uname -m | tr -d '\r')" = armv7l ] || fail 'kernel machine mismatch'
  [ "$(adb_shell id -u | tr -d '\r')" = 2000 ] || fail 'expected unprivileged ADB shell'
  [ "$(adb_shell getenforce | tr -d '\r')" = Enforcing ] || fail 'SELinux is not Enforcing'
  primary_identity=$(adb_shell getprop ro.serialno | tr -d '\r')
  network_identity=$(network_adb_cmd shell getprop ro.serialno | tr -d '\r')
  [ -n "$primary_identity" ] && [ "$primary_identity" = "$network_identity" ] || fail 'USB/network device identity mismatch'
}
announce_phase TARGET_GATE
target_gate
announce_phase ROOT_BINARY_CHECK
python3 "$HERE/check-root-binary.py" "$ROOT_BINARY" || fail 'root binary identity mismatch'
[ "$(sha256_file "$ROOT_PROFILE")" = 1ac2127f32117bb5a9b8176b5a1b3aae04070fe5843737a875ac5b25999e0fdb ] || fail 'root profile SHA-256 mismatch'
boot_id=$(adb_shell cat /proc/sys/kernel/random/boot_id | tr -d '\r')
printf '%s' "$boot_id" | grep -Eq '^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$' || fail 'invalid boot ID'
marker=/data/local/tmp/mantis-home-attempt-$boot_id
[ -z "$(adb_shell "if [ -e $marker ]; then echo tried; fi")" ] || fail 'root already attempted this boot; reboot before retry'
  announce_phase ROOT_STAGING
  REMOTE=/data/local/tmp/mantis-deploy-$(date -u +%Y%m%dT%H%M%SZ)
  adb_shell mkdir "$REMOTE"
  adb_shell chmod 755 "$REMOTE"
  adb_cmd push "$ROOT_BINARY" "$REMOTE/ghostlock_root" >/dev/null
  adb_cmd push "$ROOT_PROFILE" "$REMOTE/mantis.conf" >/dev/null
  adb_cmd push "$ACTION_SCRIPT" "$REMOTE/device-root-actions.sh" >/dev/null
  adb_shell chmod 700 "$REMOTE/ghostlock_root" "$REMOTE/mantis.conf"
  adb_shell chmod 755 "$REMOTE/device-root-actions.sh"

  for pair in "$ROOT_BINARY:ghostlock_root" "$ROOT_PROFILE:mantis.conf" "$ACTION_SCRIPT:device-root-actions.sh"; do
    local_file=${pair%%:*}; remote_file=${pair#*:}
    expected=$(sha256_file "$local_file")
    readback=$RUN_DIR/staged-readback-$remote_file
    adb_cmd pull "$REMOTE/$remote_file" "$readback" >/dev/null || fail "staged readback failed $remote_file"
    actual=$(sha256_file "$readback")
    [ "$actual" = "$expected" ] || fail "staged hash mismatch $remote_file"
    rm -f "$readback"
  done

  profile_check=$(adb_shell "$REMOTE/ghostlock_root" --profile "$REMOTE/mantis.conf" --check-profile 2>&1) || fail 'root profile check failed'
  case "$profile_check" in
    *'target=mantis-NS6711-5908-0011644900484'*'verification=live-root-verified-exact-build'*) ;;
    *) fail 'root profile check returned unexpected identity' ;;
  esac

  adb_shell touch "$marker"
  announce_phase ROOT_ACTIONS
  root_launch_status=0
  python3 "$HERE/run-bounded.py" 20 "$ADB" -s "$SERIAL" shell \
    "cd $REMOTE && MANTIS_REQUIRE_TCP_ADB=$REQUIRE_TCP_ADB nohup ./ghostlock_root --profile ./mantis.conf --tries 1 --exec ./device-root-actions.sh >root.log 2>&1 </dev/null &" \
    < /dev/null || root_launch_status=$?
  printf 'ROOT_LAUNCH_ADB_STATUS=%s\n' "$root_launch_status"
  case "$root_launch_status" in 0|124) ;; *) fail "root launcher ADB failed with status $root_launch_status" ;; esac
  root_result=
  root_deadline=$(( $(date +%s) + 300 ))
  root_next_progress=0
  while [ "$(date +%s)" -lt "$root_deadline" ]; do
    root_now=$(date +%s)
    if [ "$root_now" -ge "$root_next_progress" ]; then
      printf 'ROOT_WAIT remaining=%ss\n' "$(( root_deadline - root_now ))"
      printf 'ROOT_WAIT remaining=%ss\n' "$(( root_deadline - root_now ))" >&3
      root_next_progress=$(( root_now + 20 ))
    fi
    if root_snapshot=$(python3 "$HERE/run-bounded.py" 15 "$ADB" -s "$SERIAL" shell cat "$REMOTE/root.log" 2>/dev/null); then
      case "$root_snapshot" in
        *'fops marker absent from every reclaim socket; holding reclaim'*) root_result=fail; break ;;
        *'ROOT_ACTIONS=FAIL'*) root_result=fail; break ;;
        *'[exec] ./device-root-actions.sh exited status=0'*)
          case "$root_snapshot" in *'ROOT_ACTIONS=PASS'*) root_result=pass ;; *) root_result=fail ;; esac
          break ;;
        *'[exec] ./device-root-actions.sh exited status='*) root_result=fail; break ;;
      esac
    fi
    sleep 2
  done
  adb_cmd pull "$REMOTE/root.log" "$RUN_DIR/root.log" >/dev/null 2>&1 || true
  if [ -f "$RUN_DIR/root.log" ]; then
    sed -n 's/^\[journal\] //p' "$RUN_DIR/root.log" > "$RUN_DIR/root-actions.journal"
    if [ -s "$RUN_DIR/root-actions.journal" ]; then
      journal_md5=$(md5_file "$RUN_DIR/root-actions.journal")
      printf '%s  %s\n' "$journal_md5" root-actions.journal > "$RUN_DIR/root-actions.journal.md5"
    fi
  fi
  [ "$root_result" = pass ] || fail "root actions did not pass: ${root_result:-timeout}; inspect ROOT_ROLLBACK before reboot"
  grep -Fq '[exec] ./device-root-actions.sh exited status=0' "$RUN_DIR/root.log" || fail 'root action exit status missing'
  [ -s "$RUN_DIR/root-actions.journal" ] || fail 'root action journal missing or empty'
  [ "$(tail -n 1 "$RUN_DIR/root-actions.journal")" = complete ] || fail 'root action journal incomplete'
announce_phase VERIFY_TRANSPORTS
target_gate
printf '%s\n' 'ROOT_TRANSPORT=PASS'
