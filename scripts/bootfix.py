#!/usr/bin/env python3
"""Explicit Bootfix install/configure or restore; independent of HOME and debloat."""
import argparse
import hashlib
from pathlib import Path
import re
import os
import shutil
import urllib.request
import subprocess
import sys
import time
import mantis

PACKAGE = 'com.mantis.bootfix'
SERVICE = PACKAGE + '/.BootService'
PERMISSION = 'android.permission.WRITE_SECURE_SETTINGS'
KEYS = ('enabled_accessibility_services', 'accessibility_enabled', 'bootanim.real_home_ready')
READBACK_TIMEOUT = 6


UPSTREAM_COMMIT = 'c6c0e097d5981cee322876b6d254a906345a2823'
UPSTREAM_APK_SHA256 = 'b28d426a01784dc6b72cc94fa53e06a0b208ded617a17d5137763d8e288a711e'
UPSTREAM_APK_URL = f'https://raw.githubusercontent.com/srbh-Testing/mantis-bootfix/{UPSTREAM_COMMIT}/bootfix.apk'


def find_aapt(value=None):
    if value:
        candidate = shutil.which(str(value))
        if candidate:return str(Path(candidate).resolve())
        if Path(value).is_file() and os.access(value, os.X_OK):return str(Path(value).resolve())
        raise ValueError('aapt unavailable: ' + str(value))
    candidate = shutil.which('aapt')
    if candidate:return str(Path(candidate).resolve())
    for name in ('ANDROID_HOME', 'ANDROID_SDK_ROOT'):
        if os.environ.get(name):
            candidate = Path(os.environ[name]) / 'build-tools/35.0.0/aapt'
            if candidate.is_file() and os.access(candidate, os.X_OK):return str(candidate.resolve())
    raise ValueError('aapt is required before HOME deployment; use --aapt PATH or set ANDROID_HOME')


def prepare_apk(value=None, aapt=None):
    """Resolve/check a supplied APK or the checksum-pinned upstream APK before root."""
    aapt = find_aapt(aapt)
    if value:
        apk = Path(value).expanduser().resolve()
    else:
        source = mantis.ROOT / 'bootfix/upstream/bootfix.apk'
        if source.is_file():
            apk = source
        else:
            apk = mantis.ROOT / 'private-build/bootfix-upstream/bootfix.apk'
            if not apk.exists():
                apk.parent.mkdir(parents=True, exist_ok=True)
                temp = apk.with_suffix('.download')
                try:
                    with urllib.request.urlopen(UPSTREAM_APK_URL, timeout=30) as response:
                        data = response.read(2 * 1024 * 1024 + 1)
                    if len(data) > 2 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != UPSTREAM_APK_SHA256:
                        raise ValueError('Upstream Bootfix APK checksum mismatch')
                    temp.write_bytes(data)
                    os.replace(temp, apk)
                finally:temp.unlink(missing_ok=True)
        if hashlib.sha256(apk.read_bytes()).hexdigest() != UPSTREAM_APK_SHA256:
            raise ValueError('Pinned Bootfix APK checksum mismatch; use --bootfix-apk for an intentional custom build')
    if not apk.is_file():raise ValueError('Bootfix APK is missing: ' + str(apk))
    result = subprocess.check_output([aapt, 'dump', 'badging', str(apk)], text=True)
    if not re.search(r"^package: name='com\.mantis\.bootfix' ", result, re.M):
        raise ValueError('APK package must be com.mantis.bootfix')
    return apk.resolve(), aapt


def services(value):
    return [entry.strip() for entry in value.split(':') if entry.strip() and entry.strip() != 'null']


def merge_services(value):
    entries = services(value)
    if not any(mantis.component(entry) == mantis.component(SERVICE) for entry in entries):entries.append(SERVICE)
    return ':'.join(entries)


def service_set(value):
    return {mantis.component(entry) for entry in services(value)}


def verify_services(device, expected, backup, path):
    required = service_set(expected)
    deadline = time.monotonic() + READBACK_TIMEOUT
    while True:
        actual = device.shell('settings', '--user', '0', 'get', 'secure', 'enabled_accessibility_services')
        enabled = device.shell('settings', '--user', '0', 'get', 'secure', 'accessibility_enabled')
        backup['readback'] = {'expected_services': expected, 'actual_services': actual,
                              'accessibility_enabled': enabled}
        mantis.write_json(path, backup)
        if required.issubset(service_set(actual)) and enabled == '1':return
        if time.monotonic() >= deadline:
            raise mantis.Failure('Accessibility configuration readback failed; expected/actual values saved in ' + str(path))
        time.sleep(0.25)


def restore_settings(device, values, keys=KEYS):
    for key in keys:
        if values[key] == 'null':device.shell('settings', '--user', '0', 'delete', 'secure', key)
        else:device.shell('settings', '--user', '0', 'put', 'secure', key, values[key])
        actual = device.shell('settings', '--user', '0', 'get', 'secure', key)
        matches = service_set(actual) == service_set(values[key]) if key == 'enabled_accessibility_services' else actual == values[key]
        if not matches:raise mantis.Failure('Restore readback failed: ' + key)


def verify_boot_signal(device, backup, path):
    package = device.shell('dumpsys', 'package', PACKAGE)
    if not re.search(re.escape(PERMISSION) + r': granted=true', package):
        raise mantis.Failure('Bootfix WRITE_SECURE_SETTINGS permission readback failed')
    if not re.search(r'com\.mantis\.bootfix/(?:com\.mantis\.bootfix)?\.BootReceiver\b', package) or 'android.intent.action.BOOT_COMPLETED' not in package:
        raise mantis.Failure('Bootfix boot receiver is missing; automatic boot signaling cannot be verified')
    opened = device.shell('am', 'start', '-W', '-n', PACKAGE+'/.SignalActivity')
    if 'Error:' in opened or 'Exception' in opened:
        raise mantis.Failure('Bootfix signal activity could not be opened')
    deadline = time.monotonic() + READBACK_TIMEOUT
    while True:
        actual = device.shell('settings', '--user', '0', 'get', 'secure', 'bootanim.real_home_ready')
        backup['boot_signal'] = {'receiver_registered': True, 'permission_granted': True, 'home_ready': actual}
        mantis.write_json(path, backup)
        if actual == '1':return
        if time.monotonic() >= deadline:
            raise mantis.Failure('Bootfix Home-ready signal readback failed')
        time.sleep(0.25)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--adb', default='adb');p.add_argument('--serial', required=True)
    p.add_argument('--apply', action='store_true');p.add_argument('--output')
    action = p.add_mutually_exclusive_group(required=True)
    action.add_argument('--apk', type=Path);action.add_argument('--restore', type=Path)
    p.add_argument('--aapt', default='aapt', help='SDK build-tools aapt; checks APK identity before install')
    args = p.parse_args(argv)
    try:
        if args.apply and args.apk and not args.output:raise mantis.Failure('--output is required')
        device = mantis.Device(args.adb, args.serial);identity = device.identity()
        if args.restore:
            path, backup = mantis.read_backup(args.restore, 'bootfix', identity, args.serial)
            if not args.apply:print('PLAN: restore recorded secure settings; APK remains installed.');return 0
            restore_settings(device, backup['settings'])
            if not backup['permission_granted']:device.shell('pm', 'revoke', PACKAGE, PERMISSION)
            print('BOOTFIX_RESTORE=PASS');return 0
        apk = args.apk.expanduser().resolve()
        result = subprocess.check_output([args.aapt, 'dump', 'badging', str(apk)], text=True)
        if not re.search(r"^package: name='com\.mantis\.bootfix' ", result, re.M):
            raise mantis.Failure('APK package must be com.mantis.bootfix')
        values = {key:device.shell('settings', '--user', '0', 'get', 'secure', key) for key in KEYS}
        merged = merge_services(values['enabled_accessibility_services'])
        print('PLAN: install Bootfix; grant WRITE_SECURE_SETTINGS; use launcher-window detection or upstream boot-receiver fallback.')
        if not args.apply:return 0
        run, backup = mantis.new_backup(args.output, 'bootfix', identity, args.serial)
        permission = device.shell('dumpsys', 'package', PACKAGE)
        backup.update(settings=values, permission_granted=bool(re.search(re.escape(PERMISSION)+r': granted=true', permission)),
                      apk_sha256=hashlib.sha256(apk.read_bytes()).hexdigest())
        mantis.write_json(run/'backup.json', backup)
        try:
            # Android refuses updates signed by a different key; never uninstall automatically.
            device.run('install', '--no-streaming', '-r', str(apk), timeout=120)
            device.shell('pm', 'grant', PACKAGE, PERMISSION)
            device.shell('settings', '--user', '0', 'put', 'secure', 'enabled_accessibility_services', merged)
            device.shell('settings', '--user', '0', 'put', 'secure', 'accessibility_enabled', '1')
            try:
                verify_services(device, merged, backup, run/'backup.json')
                backup['mode'] = 'launcher-window'
            except mantis.Failure as error:
                # The pinned upstream APK signals directly from BootReceiver; newer source uses an alarm.
                # Do not leave accessibility enabled without the requested service.
                restore_settings(device, values, ('enabled_accessibility_services', 'accessibility_enabled'))
                backup.update(mode='boot-receiver', accessibility_error=str(error))
                print('BOOTFIX_ACCESSIBILITY=UNAVAILABLE; using upstream boot receiver')
            verify_boot_signal(device, backup, run/'backup.json')
            backup['status'] = 'complete'
        except (mantis.Failure, subprocess.SubprocessError):
            backup['status'] = 'failed'
            try:
                restore_settings(device, values)
                if not backup['permission_granted']:device.shell('pm', 'revoke', PACKAGE, PERMISSION)
                backup['status'] = 'settings-rolled-back'
            finally:mantis.write_json(run/'backup.json', backup)
            raise
        mantis.write_json(run/'backup.json', backup)
        print('BOOTFIX=PASS mode='+backup['mode']+' backup='+str(run/'backup.json'))
        return 0
    except (mantis.Failure, OSError, ValueError, subprocess.SubprocessError) as error:
        print('FAILED: '+str(error), file=sys.stderr);return 1


if __name__ == '__main__':sys.exit(main())
