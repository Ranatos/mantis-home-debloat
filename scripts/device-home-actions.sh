#!/system/bin/sh
# Invoked only by the exact-build temporary-root runner. Never installs or debloats apps.
set -u
# HOME parameters are prepended by the host before staging.
changed_stock=0
changed_starter=0
changed_preference=0
changed_store=0
changed_hidden_packages=
# Missing hidden-package fields mean an older backup or absent optional IMDb app: leave untouched.
HIDDEN_PLAN="${BEFORE_OTA_0:--1}:${DESIRED_OTA_0:--1}:com.amazon.tv.forcedotaupdater.v2
${BEFORE_OTA_1:--1}:${DESIRED_OTA_1:--1}:com.amazon.device.software.ota
${BEFORE_OTA_2:--1}:${DESIRED_OTA_2:--1}:com.amazon.device.software.ota.override
${BEFORE_IMDB:--1}:${DESIRED_IMDB:--1}:com.imdb.livingroom.firetv"
BEFORE_STORE=${BEFORE_STORE:--1}
DESIRED_STORE=${DESIRED_STORE:--1}
STOCK='com.amazon.tv.launcher/.ui.HomeActivity_vNext'
STARTER=com.amazon.firehomestarter
normalize() {
  package=${1%%/*}; activity=${1#*/}
  case "$activity" in .*) activity=$package$activity ;; esac
  printf '%s/%s\n' "$package" "$activity"
}
resolve_home() {
  cmd package resolve-activity --brief --user 0 -a android.intent.action.MAIN -c android.intent.category.HOME | tail -n 1
}
set_stock() {
  case "$1" in
    0) pm default-state --user 0 "$STOCK" ;;
    1) pm enable --user 0 "$STOCK" ;;
    2) pm disable --user 0 "$STOCK" ;;
    *) return 1 ;;
  esac
}
set_hidden() {
  case "$1" in
    0) pm unhide --user 0 "$STARTER" ;;
    1) pm hide --user 0 "$STARTER" ;;
    *) return 1 ;;
  esac
}
hidden() {
  dumpsys package "$STARTER" | grep -F 'User 0:' | grep -Fq 'hidden=true'
}
stock_disabled() {
  dumpsys package com.amazon.tv.launcher |
    sed -n '/^    User 0:/,/^[[:space:]]\{0,4\}[^[:space:]]/p' |
    sed -n '/^      disabledComponents:$/,/^[[:space:]]\{0,6\}[^[:space:]]/p' |
    grep -Fx '        com.amazon.tv.launcher.ui.HomeActivity_vNext' >/dev/null
}
store_hidden() {
  dumpsys package com.amazon.venezia | grep -F 'User 0:' | grep -Fq 'hidden=true'
}
set_store() {
  case "$1" in
    0) pm unhide --user 0 com.amazon.venezia ;;
    1) pm hide --user 0 com.amazon.venezia ;;
    *) return 1 ;;
  esac
}
package_hidden() {
  dumpsys package "$1" | grep -F 'User 0:' | grep -Fq 'hidden=true'
}
set_package_hidden() {
  case "$1" in
    0) pm unhide --user 0 "$2" ;;
    1) pm hide --user 0 "$2" ;;
    *) return 1 ;;
  esac
}
verify_package_hidden() {
  if [ "$1" = 1 ]; then package_hidden "$2"
  else ! package_hidden "$2"; fi
}
rollback() {
  status=0
  for ota_change in $changed_hidden_packages; do
    ota_old=${ota_change%%:*}; ota_package=${ota_change#*:}
    set_package_hidden "$ota_old" "$ota_package" || status=1
    verify_package_hidden "$ota_old" "$ota_package" || status=1
  done
  if [ "$changed_store" = 1 ]; then set_store "$BEFORE_STORE" || status=1; fi
  if [ "$changed_stock" = 1 ]; then set_stock "$BEFORE_STOCK" || status=1; fi
  if [ "$changed_starter" = 1 ]; then set_hidden "$BEFORE_HIDDEN" || status=1; fi
  if [ "$changed_preference" = 1 ] && [ "$OLD_HOME" != - ]; then
    case "$OLD_HOME" in android/*) ;; *) cmd package set-home-activity --user 0 "$OLD_HOME" || status=1 ;; esac
  fi
  if [ "$status" = 0 ]; then printf '%s\n' 'ROOT_ROLLBACK=PASS'
  else printf '%s\n' 'ROOT_ROLLBACK=FAIL'; fi
}
fail() { printf 'ROOT_ACTIONS_ERROR=%s\n' "$*"; rollback; printf '%s\n' 'ROOT_ACTIONS=FAIL'; exit 1; }
trap 'fail interrupted' HUP INT TERM
[ "$(id -u)" = 0 ] || fail not-root
[ "$(getenforce)" = Enforcing ] || fail selinux
expect_prop() {
  actual=$(getprop "$1") || fail "getprop-$1"
  [ "$actual" = "$2" ] || fail "identity-$1"
}
expect_prop ro.product.manufacturer Amazon
expect_prop ro.product.model AFTMM
expect_prop ro.product.device mantis
expect_prop ro.build.id NS6711
expect_prop ro.build.version.incremental 0011644900484
expect_prop ro.build.fingerprint 'Amazon/mantis/mantis:6.0/NS6711/5908N:user/amz-p,release-keys'
[ "$(uname -r)" = '4.4.120+' ] && [ "$(uname -m)" = armv7l ] || fail kernel
case "$BEFORE_STOCK:$DESIRED_STOCK" in [012]:[012]) ;; *) fail invalid-component-state ;; esac
case "$BEFORE_HIDDEN:$DESIRED_HIDDEN" in [01]:[01]) ;; *) fail invalid-starter-state ;; esac
case "$BEFORE_STORE:$DESIRED_STORE" in -1:-1|[01]:[01]) ;; *) fail invalid-store-state ;; esac
if [ "$DESIRED_STORE" = 1 ]; then
  pm list packages -e --user 0 | grep -Fx 'package:com.aurora.store' >/dev/null || fail aurora-not-installed
fi
# Validate every requested OTA/IMDb state before changing any packages.
for ota_entry in $HIDDEN_PLAN; do
  ota_before=${ota_entry%%:*}; ota_rest=${ota_entry#*:}
  ota_desired=${ota_rest%%:*}; ota_package=${ota_rest#*:}
  case "$ota_before:$ota_desired" in -1:-1) continue ;; [01]:[01]) ;; *) fail invalid-hidden-package-state ;; esac
  dumpsys package "$ota_package" | grep -F 'User 0:' | grep -Fq 'installed=true' || fail "hidden-package-missing-$ota_package"
done
# Keep stock Settings and device services available: only the specific Home activity changes.
for package in com.amazon.tv.launcher com.amazon.tv.settings.v2 com.android.bluetooth; do
  pm list packages -e --user 0 | grep -Fx "package:$package" >/dev/null || fail "protected-$package"
done
# Hide OTA updaters and optional IMDb within the same root transaction; restore recorded states on failure.
for ota_entry in $HIDDEN_PLAN; do
  ota_before=${ota_entry%%:*}; ota_rest=${ota_entry#*:}
  ota_desired=${ota_rest%%:*}; ota_package=${ota_rest#*:}
  [ "$ota_desired" != -1 ] || continue
  if [ "$ota_before" != "$ota_desired" ]; then
    changed_hidden_packages="$ota_before:$ota_package $changed_hidden_packages"
    set_package_hidden "$ota_desired" "$ota_package" || fail "hidden-package-state-$ota_package"
  fi
  verify_package_hidden "$ota_desired" "$ota_package" || fail "hidden-package-readback-$ota_package"
done
if [ "$BEFORE_HIDDEN" != "$DESIRED_HIDDEN" ]; then
  changed_starter=1
  set_hidden "$DESIRED_HIDDEN" || fail starter-state
fi
if [ "$BEFORE_STOCK" != "$DESIRED_STOCK" ]; then
  changed_stock=1
  set_stock "$DESIRED_STOCK" || fail component-state
fi
if [ "$DESIRED_STOCK" = 2 ]; then stock_disabled || fail component-readback
else stock_disabled && fail component-readback; fi
if [ "$DESIRED_HIDDEN" = 1 ]; then hidden || fail starter-readback
else hidden && fail starter-readback; fi
if [ "$DESIRED_STORE" != -1 ]; then
  if [ "$BEFORE_STORE" != "$DESIRED_STORE" ]; then
    changed_store=1
    set_store "$DESIRED_STORE" || fail appstore-state
  fi
  if [ "$DESIRED_STORE" = 1 ]; then store_hidden || fail appstore-readback
  else store_hidden && fail appstore-readback; fi
fi
if [ "$TARGET_HOME" != - ]; then
  changed_preference=1
  cmd package set-home-activity --user 0 "$TARGET_HOME" || fail preferred-home
  [ "$(normalize "$(resolve_home)")" = "$(normalize "$TARGET_HOME")" ] || fail home-readback
fi
printf '%s\n' '[journal] complete' 'ROOT_ACTIONS=PASS'
