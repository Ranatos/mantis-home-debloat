#!/usr/bin/env python3
"""Launcher-neutral Mantis package debloat and independent HOME setup."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = {'ro.product.manufacturer': 'Amazon', 'ro.product.model': 'AFTMM',
            'ro.product.device': 'mantis', 'ro.build.id': 'NS6711',
            'ro.build.version.incremental': '0011644900484',
            'ro.build.fingerprint': 'Amazon/mantis/mantis:6.0/NS6711/5908N:user/amz-p,release-keys'}
PROFILE_SHA256 = '1ac2127f32117bb5a9b8176b5a1b3aae04070fe5843737a875ac5b25999e0fdb'
STOCK = 'com.amazon.tv.launcher'
ACTIVITY = 'com.amazon.tv.launcher.ui.HomeActivity_vNext'
STARTER = 'com.amazon.firehomestarter'
PACKAGE = re.compile(r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+\Z')
COMPONENT = re.compile(r'([A-Za-z][A-Za-z0-9_.]*)/([A-Za-z_.$][A-Za-z0-9_.$]*)\Z')


class Failure(RuntimeError):
    pass


def component(value):
    match = COMPONENT.fullmatch(value)
    if not match or not PACKAGE.fullmatch(match[1]):
        raise Failure('Use an Android HOME component: package.name/.Activity')
    package, activity = match.groups()
    if activity.startswith('.'):
        activity = package + activity
    return package + '/' + activity


def user_state(text):
    match = re.search(r'^\s*User 0:([^\n]+)', text, re.M)
    if not match:
        raise Failure('Cannot read package state for user 0')
    fields = dict(re.findall(r'(\w+)=([^\s]+)', match[1]))
    return {'installed': fields.get('installed') == 'true', 'hidden': fields.get('hidden') == 'true',
            'enabled': int(fields.get('enabled', '0'))}


def activity_state(text):
    active = False
    bucket = None
    for line in text.splitlines():
        if re.match(r'^\s*User \d+:', line):
            active = bool(re.match(r'^\s*User 0:', line))
            bucket = None
        if not active:
            continue
        if line.strip() in ('disabledComponents:', 'enabledComponents:'):
            bucket = line.strip()
        elif line.strip() == ACTIVITY:
            return 2 if bucket == 'disabledComponents:' else 1
        elif line.strip().endswith(':'):
            bucket = None
    return 0


class Device:
    def __init__(self, adb, serial):
        self.adb, self.serial = adb, serial

    def run(self, *args, timeout=30):
        result = subprocess.run([self.adb, '-s', self.serial, *args], capture_output=True, text=True, timeout=timeout)
        if result.returncode:
            raise Failure(result.stderr.strip() or result.stdout.strip() or 'ADB command failed')
        return result.stdout.replace('\r', '').strip()

    def shell(self, *args, timeout=30):
        return self.run('shell', shlex.join(args), timeout=timeout)

    def identity(self):
        for key, expected in EXPECTED.items():
            actual = self.shell('getprop', key)
            if actual != expected:
                raise Failure(f'Unsupported target: {key}={actual!r}; expected {expected!r}')
        if self.shell('uname', '-r') != '4.4.120+' or self.shell('uname', '-m') != 'armv7l':
            raise Failure('Unsupported kernel/architecture')
        if self.shell('getenforce') != 'Enforcing':
            raise Failure('Expected SELinux Enforcing')
        identity = dict(EXPECTED)
        identity['ro.serialno'] = self.shell('getprop', 'ro.serialno')
        if not identity['ro.serialno']:
            raise Failure('Hardware serial number is unavailable')
        return identity

    def package(self, name):
        text = self.shell('dumpsys', 'package', name)
        return user_state(text), text

    def home(self):
        output = self.shell('cmd', 'package', 'resolve-activity', '--brief', '--user', '0',
                            '-a', 'android.intent.action.MAIN', '-c', 'android.intent.category.HOME')
        for line in reversed(output.splitlines()):
            if COMPONENT.fullmatch(line.strip()):
                return component(line.strip())
        return None

    def launchers(self):
        output = self.shell('cmd', 'package', 'query-activities', '--brief', '--user', '0',
                            '-a', 'android.intent.action.MAIN', '-c', 'android.intent.category.HOME')
        return list(dict.fromkeys(component(line.strip()) for line in output.splitlines()
                    if COMPONENT.fullmatch(line.strip()) and line.strip().split('/')[0]
                    not in (STOCK, STARTER, 'android', 'com.amazon.tv.settings.v2')))

    def validate_launcher(self, target):
        target = component(target)
        package = target.split('/')[0]
        if package in (STOCK, STARTER, 'android', 'com.amazon.tv.settings.v2'):
            raise Failure('Choose an installed third-party HOME launcher')
        state, _ = self.package(package)
        if not state['installed'] or state['hidden'] or state['enabled'] not in (0, 1):
            raise Failure('Selected launcher is not installed and enabled for user 0')
        output = self.shell('cmd', 'package', 'query-activities', '--brief', '--user', '0',
                            '-a', 'android.intent.action.MAIN', '-c', 'android.intent.category.HOME', '-p', package)
        candidates = [component(line.strip()) for line in output.splitlines() if COMPONENT.fullmatch(line.strip())]
        if target not in candidates:
            raise Failure('Selected component does not advertise the native Android HOME intent')
        return target


def write_json(path, data):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data, indent=2) + '\n')
    temp.chmod(0o600)
    os.replace(temp, path)


def new_backup(output, operation, identity, serial):
    if not output:
        raise Failure('--output DIRECTORY is required with --apply')
    folder = Path(output).expanduser()
    if folder.is_symlink():
        raise Failure('Backup directory must not be a symlink')
    folder.mkdir(parents=True, exist_ok=True)
    folder = folder.resolve()
    if (folder == ROOT or ROOT in folder.parents) and not (folder == ROOT / 'private-backups' or ROOT / 'private-backups' in folder.parents):
        raise Failure('Store backups outside the checkout or under its ignored private-backups directory')
    run = folder / (operation + '-' + time.strftime('%Y%m%dT%H%M%S') + '-' + secrets.token_hex(3))
    run.mkdir(mode=0o700)
    data = {'schema': 1, 'operation': operation, 'identity': identity, 'serial': serial,
            'status': 'prepared', 'created': time.time()}
    write_json(run / 'backup.json', data)
    return run, data


def read_backup(path, operation, identity, serial):
    path = Path(path).resolve()
    data = json.loads(path.read_text())
    if data.get('schema') != 1 or data.get('operation') != operation or data.get('identity') != identity or data.get('serial') != serial:
        raise Failure('Backup does not belong to this operation, device serial and exact firmware')
    return path, data


def packages(path):
    names = [line.split('#', 1)[0].strip() for line in Path(path).read_text().splitlines()]
    names = list(dict.fromkeys(n for n in names if n))
    if not names or any(not PACKAGE.fullmatch(n) for n in names):
        raise Failure('Package list must contain one valid Android package name per line')
    protected = set((ROOT / 'manifests/preserve-core.txt').read_text().split()) | {STOCK, STARTER}
    if protected.intersection(names):
        raise Failure('Package list contains protected core/HOME packages: ' + ', '.join(sorted(protected.intersection(names))))
    return names


def package_enabled(state):
    return state['installed'] and not state['hidden'] and state['enabled'] in (0, 1)


def restore_packages(device, entries):
    failed = []
    for entry in reversed(entries):
        try:
            package = entry['package']
            state = entry['before']
            command = 'default-state' if state['enabled'] == 0 else 'enable'
            device.shell('pm', command, '--user', '0', package)
            current, _ = device.package(package)
            if current != state:
                raise Failure('State readback does not match backup')
        except (Failure, OSError, subprocess.TimeoutExpired) as error:
            failed.append(str(error))
    return failed


def debloat(device, args, identity):
    plan = []
    for name in packages(args.packages):
        text = device.shell('dumpsys', 'package', name)
        if not re.search(r'^\s*User 0:', text, re.M):
            print('SKIP not installed:', name)
            continue
        state = user_state(text)
        if package_enabled(state):
            plan.append({'package': name, 'before': state})
            print('DISABLE:', name)
        else:
            print('SKIP already inactive:', name)
    if not args.apply:
        print('PLAN ONLY. Add --apply --output DIRECTORY to disable these packages. HOME is untouched.')
        return
    run, backup = new_backup(args.output, 'debloat', identity, args.serial)
    backup['entries'] = []
    write_json(run / 'backup.json', backup)
    try:
        for entry in plan:
            # Journal intent before the command: a timeout may still have changed the device.
            backup['entries'].append(entry)
            write_json(run / 'backup.json', backup)
            device.shell('pm', 'disable-user', '--user', '0', entry['package'])
            current, _ = device.package(entry['package'])
            if current['enabled'] != 3:
                raise Failure('Package disable was rejected: ' + entry['package'])
        backup['status'] = 'complete'
    except (Failure, OSError, subprocess.TimeoutExpired) as error:
        backup['rollback_errors'] = restore_packages(device, backup['entries'])
        backup['status'] = 'rollback-incomplete' if backup['rollback_errors'] else 'rolled-back'
        raise Failure(f'{error}. Status: {backup["status"]}; backup: {run / "backup.json"}') from error
    finally:
        write_json(run / 'backup.json', backup)
    print('DEBLOAT=PASS backup=' + str(run / 'backup.json'))


def root_home(device, args, run, config):
    if not args.root_binary:
        raise Failure('This HOME change needs --root-binary FILE (temporary root)')
    binary = Path(args.root_binary).resolve()
    profile = Path(args.root_profile).resolve()
    subprocess.run([sys.executable, str(ROOT / 'scripts/check-root-binary.py'), str(binary)], check=True)
    if hashlib.sha256(profile.read_bytes()).hexdigest() != PROFILE_SHA256:
        raise Failure('Root profile does not match the exact tested Mantis build')
    rows = subprocess.check_output([args.adb, 'devices', '-l'], text=True).splitlines()
    matches = [row for row in rows if row.split() and row.split()[0] == args.serial]
    if len(matches) != 1 or len(matches[0].split()) < 2 or matches[0].split()[1] != 'device':
        raise Failure('The root step requires exactly one authorized ADB device matching --serial')
    boot_id = device.shell('cat', '/proc/sys/kernel/random/boot_id')
    if not re.fullmatch(r'[a-f0-9-]{36}', boot_id):
        raise Failure('Cannot determine the current boot ID')
    marker = '/data/local/tmp/mantis-home-attempt-' + boot_id
    if device.shell('sh', '-c', f'if [ -e {marker} ]; then echo tried; fi'):
        raise Failure('A HOME root attempt already ran this boot. Reboot before another attempt.')
    remote = '/data/local/tmp/mantis-home-' + secrets.token_hex(8)
    device.shell('mkdir', remote)
    device.shell('chmod', '755', remote)
    cfg = run / 'home.conf'
    cfg.write_text(''.join(key + '=' + shlex.quote(str(value)) + '\n' for key, value in config.items()))
    files = {binary: 'ghostlock_root', profile: 'mantis.conf', ROOT / 'scripts/device-home-actions.sh': 'device-home-actions.sh', cfg: 'home.conf'}
    for local, name in files.items():
        device.run('push', str(local), remote + '/' + name, timeout=180)
        copy = run / ('readback-' + name)
        device.run('pull', remote + '/' + name, str(copy), timeout=180)
        if hashlib.sha256(local.read_bytes()).digest() != hashlib.sha256(copy.read_bytes()).digest():
            raise Failure('Staged file readback mismatch: ' + name)
        copy.unlink()
    device.shell('chmod', '700', remote + '/ghostlock_root')
    # GhostLock changes UID before sh reads the shell-owned action and config.
    # Keep them readable across that transition, and writable only by their owner.
    device.shell('chmod', '755', remote + '/device-home-actions.sh')
    device.shell('chmod', '644', remote + '/home.conf', remote + '/mantis.conf')
    permissions = device.shell('ls', '-ldnZ', remote, remote + '/device-home-actions.sh', remote + '/home.conf')
    (run / 'staging-permissions.log').write_text(permissions + '\n')
    checked = device.shell(remote + '/ghostlock_root', '--profile', remote + '/mantis.conf', '--check-profile')
    if 'target=mantis-NS6711-5908-0011644900484' not in checked or 'verification=live-root-verified-exact-build' not in checked:
        raise Failure('Live root profile check failed')
    device.shell('touch', marker)
    command = f'cd {remote} && nohup ./ghostlock_root --profile ./mantis.conf --tries 1 --exec ./device-home-actions.sh >root.log 2>&1 </dev/null &'
    try:
        device.run('shell', command, timeout=20)
    except subprocess.TimeoutExpired:
        pass  # nohup can keep the ADB transport open; inspect the device log, never relaunch.
    deadline = time.monotonic() + 300
    log = ''
    root_reported = False
    while time.monotonic() < deadline:
        try:
            log = device.shell('cat', remote + '/root.log', timeout=10)
            (run / 'root.log').write_text(log)
        except (Failure, subprocess.TimeoutExpired):
            time.sleep(2)
            continue
        if '[ROOT] uid=0 exec-only SELinux=Enforcing' in log and not root_reported:
            print('GHOSTLOCK_ROOT=PASS; waiting for HOME action', flush=True)
            root_reported = True
        if 'ROOT_HOME=FAIL' in log or 'holding reclaim' in log or 'preloaded read slot failed' in log:
            break
        if '[exec] ./device-home-actions.sh exited status=0' in log:
            if 'ROOT_HOME=PASS' not in log:
                break
            if device.shell('id', '-u') != '2000' or device.shell('getenforce') != 'Enforcing':
                raise Failure('Unexpected privilege/SELinux state after the root action')
            print('ROOT_HOME=PASS; temporary root only; device was not rebooted.')
            return
        if '[exec] ./device-home-actions.sh exited status=' in log:
            break
        time.sleep(2)
    if root_reported:
        raise Failure('GhostLock obtained root, but the HOME action did not succeed. Inspect backup/root.log; reboot before another attempt.')
    raise Failure('GhostLock did not report root success. Inspect backup/root.log; reboot before another attempt.')


def home(device, args, identity):
    target = device.validate_launcher(args.launcher) if args.launcher else None
    if not device.launchers():
        raise Failure("Install and enable at least one third-party native HOME launcher first")
    _, stock = device.package(STOCK)
    starter, _ = device.package(STARTER)
    before = {'stock_component': activity_state(stock), 'starter_hidden': starter['hidden'], 'home': device.home()}
    needs_root = before['stock_component'] != 2 or not starter['hidden']
    print('HOME target:', target)
    print('Temporary root required:', needs_root)
    if not args.apply:
        print('PLAN ONLY. No packages installed/debloated; no settings changed. Add --apply --output DIRECTORY.')
        return
    if needs_root and not args.root_binary:
        raise Failure('--root-binary FILE is required before changing HOME on this device')
    if target:
        # Verify the selected app really opens before touching stock Home.
        result = device.shell('am', 'start', '-W', '-n', target)
        if 'Error:' in result or 'Exception' in result:
            raise Failure('Selected launcher could not be opened; stock Home was not changed')
        window = device.shell('dumpsys', 'window', 'windows')
        focus = re.search(r'mCurrentFocus=[^\n]*', window)
        if not focus or target.split('/')[0] + '/' not in focus.group():
            raise Failure('Selected launcher did not obtain focus; stock Home was not changed')
    run, backup = new_backup(args.output, 'home', identity, args.serial)
    backup.update(before=before, target=target)
    write_json(run / 'backup.json', backup)
    try:
        if needs_root:
            root_home(device, args, run, {'TARGET_HOME': target or '-', 'OLD_HOME': before['home'] or '-',
                'BEFORE_STOCK': before['stock_component'], 'BEFORE_HIDDEN': int(before['starter_hidden']),
                'DESIRED_STOCK': 2, 'DESIRED_HIDDEN': 1})
        elif target:
            device.shell('cmd', 'package', 'set-home-activity', '--user', '0', target)
        if target and device.home() != target:
            raise Failure('HOME readback does not match the requested launcher')
        _, stock_after = device.package(STOCK)
        starter_after, _ = device.package(STARTER)
        if activity_state(stock_after) != 2 or not starter_after['hidden'] or not device.launchers():
            raise Failure('Stock HOME state or available launchers failed readback')
        backup['status'] = 'complete'
    except (Failure, subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
        backup['status'] = 'failed-inspect-root-log'
        raise Failure(f'{error}; backup: {run / "backup.json"}') from error
    finally:
        write_json(run / 'backup.json', backup)
    print('HOME=PASS backup=' + str(run / 'backup.json'))


def restore(device, args, identity):
    operation = 'home' if args.command == 'restore-home' else 'debloat'
    path, backup = read_backup(args.backup, operation, identity, args.serial)
    print('RESTORE:', operation, path)
    if not args.apply:
        print('PLAN ONLY. Add --apply to restore recorded changes.')
        return
    if operation == 'debloat':
        failures = restore_packages(device, backup['entries'])
        if failures:
            raise Failure('Restore incomplete: ' + '; '.join(failures))
    else:
        before = backup['before']
        _, stock = device.package(STOCK)
        starter, _ = device.package(STARTER)
        needs_root = activity_state(stock) != before['stock_component'] or starter['hidden'] != before['starter_hidden']
        old_home = before.get('home')
        if old_home:
            old_home = component(old_home)
        if not old_home or old_home.startswith('android/'):
            raise Failure('Backup has no previous resolved HOME. Choose an installed launcher with the home command instead.')
        if needs_root:
            run = path.parent / ('restore-' + secrets.token_hex(4));run.mkdir(mode=0o700)
            root_home(device, args, run, {'TARGET_HOME': old_home, 'OLD_HOME': device.home() or '-',
                'BEFORE_STOCK': activity_state(stock), 'BEFORE_HIDDEN': int(starter['hidden']),
                'DESIRED_STOCK': before['stock_component'], 'DESIRED_HIDDEN': int(before['starter_hidden'])})
        else:
            device.shell('cmd', 'package', 'set-home-activity', '--user', '0', old_home)
        if device.home() != old_home:
            raise Failure('Restored HOME did not match backup')
    print('RESTORE=PASS')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--adb', default='adb')
    parser.add_argument('--serial', required=True, help='Explicit authorized ADB identifier: USB serial or IP:port')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('audit', help='Read-only device/launcher inventory')
    d = commands.add_parser('debloat', help='Preview or disable packages; never changes HOME')
    d.add_argument('--packages', default=str(ROOT / 'manifests/remove-user0.txt'))
    d.add_argument('--output')
    h = commands.add_parser('home', help='Preview or select an installed native HOME launcher')
    h.add_argument('--launcher', help='Optional package.name/.HomeActivity; otherwise preserve native HOME choice')
    h.add_argument('--output')
    rd = commands.add_parser('restore-debloat');rd.add_argument('--backup', required=True)
    rh = commands.add_parser('restore-home');rh.add_argument('--backup', required=True)
    for p in (d, h, rd, rh):
        p.add_argument('--apply', action='store_true', help='Actually change the device; default is preview')
    for p in (h, rh):
        p.add_argument('--root-binary')
        p.add_argument('--root-profile', default=str(ROOT / 'exploit/profiles/mantis-NS6711-5908.conf'))
    args = parser.parse_args(argv)
    try:
        if getattr(args, 'apply', False):
            if args.command in ('home', 'debloat') and not args.output:
                raise Failure('--output DIRECTORY is required with --apply')
        device = Device(args.adb, args.serial)
        identity = device.identity()
        if args.command == 'audit':
            print(json.dumps(identity, indent=2))
            print(device.shell('cmd', 'package', 'query-activities', '--brief', '--user', '0', '-a', 'android.intent.action.MAIN', '-c', 'android.intent.category.HOME'))
            print('Current HOME:', device.home())
        elif args.command == 'debloat':debloat(device, args, identity)
        elif args.command == 'home':home(device, args, identity)
        else:restore(device, args, identity)
        return 0
    except (Failure, OSError, ValueError, subprocess.SubprocessError) as error:
        print('FAILED: ' + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
