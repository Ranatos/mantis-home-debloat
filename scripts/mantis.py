#!/usr/bin/env python3
"""Launcher-neutral Mantis package debloat and independent HOME setup."""
import argparse
import host_tools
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
STOCK = 'com.amazon.tv.launcher'
ACTIVITY = 'com.amazon.tv.launcher.ui.HomeActivity_vNext'
STARTER = 'com.amazon.firehomestarter'
APPSTORE = 'com.amazon.venezia'
IMDB = 'com.imdb.livingroom.firetv'
OTA_PACKAGES = ('com.amazon.tv.forcedotaupdater.v2', 'com.amazon.device.software.ota',
                'com.amazon.device.software.ota.override')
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
        if 'Unable to find package' in text or 'Unknown package:' in text:
            return {'installed': False, 'hidden': False, 'enabled': 0}, text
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
        print('PLAN ONLY. Add --apply to disable these packages. HOME is untouched.')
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
        raise Failure('This HOME change needs --root-binary FILE')
    network = getattr(args, 'network_serial', None)
    if not network:
        raise Failure('--network-serial IP:5555 is required alongside USB --serial for root')
    # Parameterize the HOME-only payload; all transport/staging remains in the shell runner.
    action = run / 'device-root-actions.sh'
    parameters = ''.join(key + '=' + shlex.quote(str(value)) + '\n' for key, value in config.items())
    body = (ROOT / 'scripts/device-home-actions.sh').read_text().split('\n', 1)[1]
    action.write_text('#!/system/bin/sh\n' + parameters + body)
    action.chmod(0o700)
    subprocess.run(['sh', str(ROOT / 'scripts/run-home-root.sh'),
                    '--adb', args.adb, '--serial', args.serial, '--network-serial', network,
                    '--root-binary', str(Path(args.root_binary).resolve()),
                    '--root-profile', str(Path(args.root_profile).resolve()),
                    '--action-script', str(action.resolve()), '--run-dir', str(run.resolve())], check=True)


def prepare_home_bootfix(args):
    import bootfix
    return bootfix.prepare_apk(getattr(args, 'bootfix_apk', None), getattr(args, 'aapt', None))


def install_home_bootfix(args, run, apk, aapt):
    subprocess.run([sys.executable, str(ROOT / 'scripts/bootfix.py'),
                    '--adb', args.adb, '--serial', args.serial, '--apk', str(apk), '--aapt', aapt,
                    '--apply', '--output', str(run / 'bootfix')], check=True)


def ota_states(device, packages=OTA_PACKAGES):
    states = {}
    for package in packages:
        if package not in OTA_PACKAGES:raise Failure('Unknown OTA package in backup')
        state, _ = device.package(package)
        if not state['installed']:raise Failure('Required OTA package unavailable: ' + package)
        states[package] = state['hidden']
    return states


def ota_config(before, desired):
    config = {}
    for package, hidden in desired.items():
        if package not in OTA_PACKAGES or type(hidden) is not bool or type(before.get(package)) is not bool:
            raise Failure('Invalid OTA state in backup')
        index = OTA_PACKAGES.index(package)
        config['BEFORE_OTA_' + str(index)] = int(before[package])
        config['DESIRED_OTA_' + str(index)] = int(hidden)
    return config


def verify_ota(device, expected):
    if ota_states(device, expected) != expected:raise Failure('OTA update-blocking state readback failed')


def home(device, args, identity):
    target = device.validate_launcher(args.launcher) if args.launcher else None
    if not device.launchers():
        raise Failure("Install and enable at least one third-party native HOME launcher first")
    _, stock = device.package(STOCK)
    starter, _ = device.package(STARTER)
    before = {'stock_component': activity_state(stock), 'starter_hidden': starter['hidden'], 'home': device.home()}
    appstore, _ = device.package(APPSTORE)
    before['appstore_hidden'] = appstore['hidden'] if appstore['installed'] else None
    before['ota_hidden'] = ota_states(device)
    imdb, _ = device.package(IMDB)
    before['imdb_hidden'] = imdb['hidden'] if imdb['installed'] else None
    keep_appstore = getattr(args, 'keep_amazon_appstore', False)
    desired_store = 0 if keep_appstore else 1
    if before['appstore_hidden'] is None:desired_store = -1
    print('HOME target:', target or 'native Android choice')
    print('APPSTORE: keep/show Amazon; skip Aurora' if keep_appstore else 'APPSTORE: install latest stable Aurora, then hide Amazon Appstore')
    print('OTA: hide all three Fire OS update packages using temporary root')
    print('IMDb: hide visible TV app if installed')
    print('HOME deployment uses temporary root, then automatically installs/configures Bootfix.')
    if not args.apply:
        print('PLAN ONLY. HOME replacement then Bootfix installation/configuration. Add --apply.')
        return
    if not args.root_binary:
        raise Failure('--root-binary FILE is required before changing HOME on this device')
    if not getattr(args, 'network_serial', None):
        raise Failure('--network-serial IP:5555 is required alongside USB --serial for HOME deployment')
    bootfix_apk, bootfix_aapt = prepare_home_bootfix(args)
    aurora_release = None
    if not keep_appstore:
        import aurora
        aurora_release = aurora.prepare(ROOT / 'private-build/aurora', bootfix_aapt, getattr(args, 'apksigner', None))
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
    phase = 'aurora' if aurora_release is not None else 'root'
    try:
        if aurora_release is not None:
            import aurora
            aurora.install(device, aurora_release)
            backup['aurora'] = aurora_release
            write_json(run / 'backup.json', backup)
        phase = 'root'
        root_home(device, args, run, {'TARGET_HOME': target or '-', 'OLD_HOME': before['home'] or '-',
            'BEFORE_STOCK': before['stock_component'], 'BEFORE_HIDDEN': int(before['starter_hidden']),
            'DESIRED_STOCK': 2, 'DESIRED_HIDDEN': 1,
            'BEFORE_STORE': int(before['appstore_hidden']) if before['appstore_hidden'] is not None else -1,
            'DESIRED_STORE': desired_store,
            'BEFORE_IMDB': int(before['imdb_hidden']) if before['imdb_hidden'] is not None else -1,
            'DESIRED_IMDB': 1 if before['imdb_hidden'] is not None else -1,
            **ota_config(before['ota_hidden'], dict.fromkeys(OTA_PACKAGES, True))})
        if target and device.home() != target:
            raise Failure('HOME readback does not match the requested launcher')
        _, stock_after = device.package(STOCK)
        starter_after, _ = device.package(STARTER)
        if activity_state(stock_after) != 2 or not starter_after['hidden'] or not device.launchers():
            raise Failure('Stock HOME state or available launchers failed readback')
        if desired_store != -1:
            store_after, _ = device.package(APPSTORE)
            if int(store_after['hidden']) != desired_store:raise Failure('Amazon Appstore visibility readback failed')
        verify_ota(device, dict.fromkeys(OTA_PACKAGES, True))
        if before['imdb_hidden'] is not None:
            imdb_after, _ = device.package(IMDB)
            if not imdb_after['installed'] or not imdb_after['hidden']:raise Failure('IMDb visibility readback failed')
        backup.update(home_status='complete', status='home-complete-bootfix-pending',
                      bootfix_output=str(run / 'bootfix'), bootfix_apk_sha256=hashlib.sha256(bootfix_apk.read_bytes()).hexdigest())
        write_json(run / 'backup.json', backup)
        print('HOME_REPLACEMENT=PASS; configuring Bootfix', flush=True)
        install_home_bootfix(args, run, bootfix_apk, bootfix_aapt)
        backup.update(status='complete', bootfix_status='complete')
    except (Failure, OSError, ValueError, subprocess.SubprocessError) as error:
        if backup.get('home_status') == 'complete':
            backup.update(status='home-complete-bootfix-failed', bootfix_status='failed')
            raise Failure(f'HOME replacement succeeded, but Bootfix failed: {error}; configure Bootfix separately without repeating root. Backup: {run / "backup.json"}') from error
        backup['status'] = 'aurora-failed-before-root' if phase == 'aurora' else 'failed-inspect-root-log'
        prefix = 'Aurora failed before root; Amazon Appstore was not hidden. ' if phase == 'aurora' else ''
        raise Failure(f'{prefix}{error}; backup: {run / "backup.json"}') from error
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
        store_before = before.get('appstore_hidden')
        store_current = None
        if store_before is not None:
            store_current, _ = device.package(APPSTORE)
            needs_root = needs_root or store_current['hidden'] != store_before
        imdb_before = before.get('imdb_hidden')
        imdb_current = None
        if imdb_before is not None:
            if type(imdb_before) is not bool:raise Failure('Invalid IMDb state in backup')
            imdb_current, _ = device.package(IMDB)
            if not imdb_current['installed']:raise Failure('Recorded IMDb package is no longer installed')
            needs_root = needs_root or imdb_current['hidden'] != imdb_before
        ota_before = before.get('ota_hidden', {})
        if not isinstance(ota_before, dict):raise Failure('Invalid OTA backup')
        ota_current = ota_states(device, ota_before)
        ota_restore = ota_config(ota_current, ota_before)
        needs_root = needs_root or ota_current != ota_before
        old_home = before.get('home')
        if old_home:
            old_home = component(old_home)
        if not old_home or old_home.startswith('android/'):
            raise Failure('Backup has no previous resolved HOME. Choose an installed launcher with the home command instead.')
        if needs_root:
            run = path.parent / ('restore-' + secrets.token_hex(4));run.mkdir(mode=0o700)
            root_home(device, args, run, {'TARGET_HOME': old_home, 'OLD_HOME': device.home() or '-',
                'BEFORE_STOCK': activity_state(stock), 'BEFORE_HIDDEN': int(starter['hidden']),
                'DESIRED_STOCK': before['stock_component'], 'DESIRED_HIDDEN': int(before['starter_hidden']),
                'BEFORE_STORE': int(store_current['hidden']) if store_current is not None else -1,
                'DESIRED_STORE': int(store_before) if store_before is not None else -1,
                'BEFORE_IMDB': int(imdb_current['hidden']) if imdb_current is not None else -1,
                'DESIRED_IMDB': int(imdb_before) if imdb_before is not None else -1,
                **ota_restore})
        else:
            device.shell('cmd', 'package', 'set-home-activity', '--user', '0', old_home)
        if device.home() != old_home:
            raise Failure('Restored HOME did not match backup')
        verify_ota(device, ota_before)
        if imdb_before is not None:
            imdb_after, _ = device.package(IMDB)
            if imdb_after['hidden'] != imdb_before:raise Failure('Restored IMDb state does not match backup')
    print('RESTORE=PASS')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--adb', default=host_tools.adb_default())
    parser.add_argument('--serial', required=True, help='Explicit authorized ADB identifier: USB serial or IP:port')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('audit', help='Read-only device/launcher inventory')
    d = commands.add_parser('debloat', help='Preview or disable packages; never changes HOME')
    d.add_argument('--packages', default=str(ROOT / 'manifests/remove-user0.txt'))
    d.add_argument('--output', default=str(ROOT / 'private-backups'), help='Backup directory (default: repository private-backups)')
    h = commands.add_parser('home', help='Deploy HOME replacement using temporary root; also supports repeated runs')
    h.add_argument('--launcher', help='Optional package.name/.HomeActivity; otherwise preserve native HOME choice')
    h.add_argument('--output', default=str(ROOT / 'private-backups'), help='Backup directory (default: repository private-backups)')
    h.add_argument('--bootfix-apk', help='Optional trusted Bootfix APK; default is pinned upstream APK')
    h.add_argument('--aapt', help='SDK aapt path for APK validation before root')
    h.add_argument('--apksigner', help='SDK apksigner path for official Aurora signer verification')
    h.add_argument('--keep-amazon-appstore', action='store_true', help='Keep/show Amazon Appstore and skip Aurora installation')
    rd = commands.add_parser('restore-debloat');rd.add_argument('--backup', required=True)
    rh = commands.add_parser('restore-home');rh.add_argument('--backup', required=True)
    for p in (d, h, rd, rh):
        p.add_argument('--apply', action='store_true', help='Actually change the device; default is preview')
    for p in (h, rh):
        p.add_argument('--network-serial', help='Additional authorized network ADB connection to the same USB device')
        p.add_argument('--root-binary', default=str(ROOT / 'private-build/ghostlock_root'), help='Root executable (default: original Mantis build in private-build/ghostlock_root)')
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
