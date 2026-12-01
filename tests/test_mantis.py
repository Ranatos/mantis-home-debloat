import contextlib
import copy
import importlib.util
import io
import json
import sys
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))

spec = importlib.util.spec_from_file_location('mantis', Path(__file__).resolve().parents[1] / 'scripts/mantis.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
IDENTITY = dict(m.EXPECTED, **{'ro.serialno': 'TEST-HARDWARE'})
TARGET = 'example.launcher/example.launcher.Home'


def dump(state, component_state=0):
    text = '    User 0: installed=true hidden=%s enabled=%d\n' % (str(state['hidden']).lower(), state['enabled'])
    if component_state:
        text += '      %sComponents:\n        %s\n' % ('disabled' if component_state == 2 else 'enabled', m.ACTIVITY)
    return text


class FakeDevice:
    def __init__(self):
        self.states = {'example.bloat.one': {'installed': True, 'hidden': False, 'enabled': 0},
                       'example.bloat.two': {'installed': True, 'hidden': False, 'enabled': 1},
                       m.STOCK: {'installed': True, 'hidden': False, 'enabled': 0},
                       m.STARTER: {'installed': True, 'hidden': True, 'enabled': 0},
                       m.APPSTORE: {'installed': True, 'hidden': False, 'enabled': 0},
                       m.IMDB: {'installed': True, 'hidden': False, 'enabled': 0}}
        for package in m.OTA_PACKAGES:
            self.states[package] = {'installed': True, 'hidden': False, 'enabled': 0}
        self.calls = []
        self.current_home = 'old.launcher/old.launcher.Home'
        self.fail_package = None

    def package(self, name):
        state = copy.deepcopy(self.states.get(name, {'installed': True, 'hidden': False, 'enabled': 0}))
        return state, dump(state, 2 if name == m.STOCK else 0)

    def launchers(self):return [TARGET]
    def home(self):return self.current_home
    def validate_launcher(self, target):return m.component(target)

    def shell(self, *args, **kwargs):
        self.calls.append(args)
        if args[:2] == ('dumpsys', 'package'):
            return self.package(args[2])[1] if args[2] in self.states else 'Unable to find package'
        if args[:2] == ('pm', 'disable-user'):
            if args[-1] == self.fail_package:raise m.Failure('simulated rejection')
            self.states[args[-1]]['enabled'] = 3
            return 'disabled-user'
        if args[0] == 'pm' and args[1] in ('enable', 'default-state'):
            self.states[args[-1]]['enabled'] = 0 if args[1] == 'default-state' else 1
            return 'restored'
        if args[:3] == ('am', 'start', '-W'):return 'Starting: Intent'
        if args[:2] == ('dumpsys', 'window'):return 'mCurrentFocus=Window{42 u0 example.launcher/.Home}'
        if args[:3] == ('cmd', 'package', 'set-home-activity'):
            self.current_home = args[-1];return 'Success'
        raise AssertionError(args)


class MantisTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.list = self.path / 'packages.txt'
        self.list.write_text('example.bloat.one\nexample.bloat.two\n')
        self.device = FakeDevice()
        self.args = SimpleNamespace(packages=str(self.list), apply=False, output=str(self.path / 'backups'),
                                    serial='TEST', launcher=TARGET, root_binary='/mock/fixed-root', network_serial='192.0.2.1:5555')
        def root_action(device, args, run, config):
            for index, package in enumerate(m.OTA_PACKAGES):
                if 'DESIRED_OTA_'+str(index) in config:
                    device.states[package]['hidden'] = bool(config['DESIRED_OTA_'+str(index)])
            if config.get('DESIRED_IMDB',-1) != -1:device.states[m.IMDB]['hidden']=bool(config['DESIRED_IMDB'])
            if config['TARGET_HOME'] != '-':device.current_home = config['TARGET_HOME']
            if config.get('DESIRED_STORE',-1) != -1:device.states[m.APPSTORE]['hidden']=bool(config['DESIRED_STORE'])
        self.root = patch.object(m, 'root_home', side_effect=root_action).start()
        self.addCleanup(patch.stopall)
        self.apk = self.path / 'bootfix.apk';self.apk.write_bytes(b'mock-apk')
        self.prepare_bootfix = patch.object(m, 'prepare_home_bootfix', return_value=(self.apk, 'aapt')).start()
        self.install_bootfix = patch.object(m, 'install_home_bootfix').start()
        self.prepare_aurora = patch('aurora.prepare', return_value={'apk':'mock.apk','version':'99.0'}).start()
        self.install_aurora = patch('aurora.install').start()

    def quiet(self, f, *args):
        with contextlib.redirect_stdout(io.StringIO()):return f(*args)

    def test_component_normalization_and_injection_rejection(self):
        self.assertEqual(m.component('example.launcher/.Home'), TARGET)
        for bad in ('example.launcher/.Home;id', 'example/.Home', 'a.b/c d', 'a.b/$(id)'):
            with self.assertRaises(m.Failure):m.component(bad)

    def test_component_parser_uses_user_zero_and_correct_bucket(self):
        state = {'hidden': False, 'enabled': 0}
        self.assertEqual(m.activity_state(dump(state, 2)), 2)
        other = dump(state) + '    User 1: enabled=0\n      disabledComponents:\n        ' + m.ACTIVITY + '\n'
        self.assertEqual(m.activity_state(other), 0)
        self.assertEqual(m.activity_state(dump(state, 1)), 1)

    def test_default_debloat_cannot_include_home(self):
        names = m.packages(m.ROOT / 'manifests/remove-user0.txt')
        self.assertNotIn(m.STOCK, names);self.assertNotIn(m.STARTER, names)
        self.list.write_text(m.STOCK + '\n')
        with self.assertRaises(m.Failure):m.packages(self.list)

    def test_debloat_preview_only_reads_and_creates_no_backup(self):
        self.quiet(m.debloat, self.device, self.args, IDENTITY)
        self.assertTrue(all(c[:2] == ('dumpsys', 'package') for c in self.device.calls))
        self.assertFalse(Path(self.args.output).exists())

    def test_already_disabled_package_is_not_reenabled_on_restore(self):
        self.device.states['example.bloat.two']['enabled'] = 3
        self.args.apply = True
        self.quiet(m.debloat, self.device, self.args, IDENTITY)
        path = next(Path(self.args.output).glob('*/backup.json'))
        data = json.loads(path.read_text())
        self.assertEqual([e['package'] for e in data['entries']], ['example.bloat.one'])
        self.assertEqual(m.restore_packages(self.device, data['entries']), [])
        self.assertEqual(self.device.states['example.bloat.two']['enabled'], 3)

    def test_failed_debloat_rolls_back_only_recorded_packages_and_never_home(self):
        self.args.apply = True;before = copy.deepcopy(self.device.states)
        self.device.fail_package = 'example.bloat.two'
        with self.assertRaises(m.Failure):self.quiet(m.debloat, self.device, self.args, IDENTITY)
        self.assertEqual(self.device.states, before)
        data = json.loads(next(Path(self.args.output).glob('*/backup.json')).read_text())
        self.assertEqual(data['status'], 'rolled-back')
        self.assertTrue(all(m.STOCK not in c and m.STARTER not in c for c in self.device.calls))

    def test_home_preview_never_opens_app_or_changes_settings(self):
        self.quiet(m.home, self.device, self.args, IDENTITY)
        self.assertEqual(self.device.calls, [])
        self.assertFalse(Path(self.args.output).exists())

    def test_repeated_home_deployment_executes_root_without_debloat(self):
        self.args.apply = True
        self.quiet(m.home, self.device, self.args, IDENTITY)
        self.assertEqual(self.device.current_home, TARGET)
        self.root.assert_called_once()
        self.assertTrue(all(c[0] != 'pm' for c in self.device.calls))
        backup = json.loads(next(Path(self.args.output).glob('*/backup.json')).read_text())
        self.assertEqual(backup['operation'], 'home')

    def test_native_choice_does_not_set_preference_or_open_app(self):
        self.args.launcher = None;self.args.apply = True
        self.quiet(m.home, self.device, self.args, IDENTITY)
        self.assertEqual(self.device.calls, [])
        self.assertEqual(self.device.current_home, 'old.launcher/old.launcher.Home')

    def test_no_alternative_home_rejected_before_changes(self):
        self.device.launchers = lambda: []
        self.args.apply = True
        with self.assertRaises(m.Failure):self.quiet(m.home, self.device, self.args, IDENTITY)
        self.assertEqual(self.device.calls, [])

    def test_repeated_home_preserves_native_choice_and_existing_states(self):
        self.args.launcher = None;self.args.apply = True
        self.quiet(m.home, self.device, self.args, IDENTITY)
        self.root.assert_called_once()
        config = self.root.call_args[0][3]
        self.assertEqual(config['TARGET_HOME'], '-')
        self.assertEqual(config['BEFORE_STOCK'], config['DESIRED_STOCK'])
        self.assertEqual(config['BEFORE_HIDDEN'], config['DESIRED_HIDDEN'])
        self.assertEqual(self.device.calls, [])

    def test_bootfix_runs_only_after_root_and_home_readback(self):
        self.args.apply = True
        order = []
        def root(device, args, run, config):
            order.append('root');device.current_home = config['TARGET_HOME']
            for package in m.OTA_PACKAGES:device.states[package]['hidden'] = True
            device.states[m.IMDB]['hidden'] = True
            device.states[m.APPSTORE]['hidden'] = True
        def bootfix(args, run, apk, aapt):
            self.assertEqual(self.device.current_home, TARGET)
            order.append('bootfix')
        self.root.side_effect = root;self.install_bootfix.side_effect = bootfix
        self.quiet(m.home, self.device, self.args, IDENTITY)
        self.assertEqual(order, ['root', 'bootfix'])

    def test_missing_bootfix_prerequisite_stops_before_root(self):
        self.args.apply = True
        self.prepare_bootfix.side_effect = ValueError('aapt missing')
        with self.assertRaises(ValueError):self.quiet(m.home, self.device, self.args, IDENTITY)
        self.root.assert_not_called();self.install_bootfix.assert_not_called()
        self.assertEqual(self.device.calls, [])

    def test_root_failure_never_installs_bootfix(self):
        self.args.apply = True
        self.root.side_effect = m.Failure('root failed')
        with self.assertRaises(m.Failure):self.quiet(m.home, self.device, self.args, IDENTITY)
        self.install_bootfix.assert_not_called()

    def test_bootfix_failure_preserves_successful_home_backup(self):
        self.args.apply = True
        self.install_bootfix.side_effect = m.Failure('signature mismatch')
        with self.assertRaisesRegex(m.Failure, 'HOME replacement succeeded, but Bootfix failed'):
            self.quiet(m.home, self.device, self.args, IDENTITY)
        backup=json.loads(next(Path(self.args.output).glob('*/backup.json')).read_text())
        self.assertEqual(backup['status'], 'home-complete-bootfix-failed')
        self.assertEqual(backup['home_status'], 'complete')
        self.assertEqual(self.device.current_home, TARGET)

    def test_default_replacement_installs_aurora_before_hiding_amazon_store(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        self.args.apply=True
        module=SimpleNamespace(prepare=Mock(return_value={'apk':'mock.apk','version':'99.0'}),install=Mock())
        with patch.dict('sys.modules',{'aurora':module}):
            self.quiet(m.home,self.device,self.args,IDENTITY)
        module.prepare.assert_called_once();module.install.assert_called_once()
        self.assertTrue(self.device.states[m.APPSTORE]['hidden'])
        self.assertEqual(self.root.call_args[0][3]['DESIRED_STORE'],1)

    def test_home_has_no_keep_appstore_flag(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as result:
            m.main(['--serial','TEST','home','--keep-amazon-appstore'])
        self.assertEqual(result.exception.code, 2)
        self.root.assert_not_called()
        self.prepare_aurora.assert_not_called()

    def test_aurora_failure_stops_before_root_and_preserves_store(self):
        self.args.apply = True
        self.install_aurora.side_effect = m.Failure('Aurora install failed')
        with self.assertRaisesRegex(m.Failure, 'Amazon Appstore was not hidden'):
            self.quiet(m.home, self.device, self.args, IDENTITY)
        self.root.assert_not_called()
        self.install_bootfix.assert_not_called()
        self.assertFalse(self.device.states[m.APPSTORE]['hidden'])

    def test_preview_does_not_download_or_install_aurora(self):
        self.quiet(m.home, self.device, self.args, IDENTITY)
        self.prepare_aurora.assert_not_called()
        self.install_aurora.assert_not_called()
        self.root.assert_not_called()

    def test_home_records_blocks_and_restores_mixed_ota_states(self):
        self.args.apply = True
        self.device.states[m.OTA_PACKAGES[0]]['hidden'] = True
        self.device.states[m.OTA_PACKAGES[1]]['enabled'] = 3
        expected = {p:self.device.states[p]['hidden'] for p in m.OTA_PACKAGES}
        self.quiet(m.home,self.device,self.args,IDENTITY)
        path = next(Path(self.args.output).glob('*/backup.json'))
        backup = json.loads(path.read_text())
        self.assertEqual(backup['before']['ota_hidden'],expected)
        self.assertTrue(all(self.device.states[p]['hidden'] for p in m.OTA_PACKAGES))
        self.args.command='restore-home';self.args.backup=str(path)
        self.quiet(m.restore,self.device,self.args,IDENTITY)
        self.assertEqual({p:self.device.states[p]['hidden'] for p in m.OTA_PACKAGES},expected)
        self.assertEqual(self.device.states[m.OTA_PACKAGES[1]]['enabled'],3)

    def test_missing_ota_package_stops_before_root(self):
        self.args.apply=True
        self.device.states[m.OTA_PACKAGES[0]]['installed']=False
        with self.assertRaisesRegex(m.Failure,'Required OTA package'):
            self.quiet(m.home,self.device,self.args,IDENTITY)
        self.root.assert_not_called();self.install_bootfix.assert_not_called()

    def test_legacy_home_backup_without_ota_does_not_change_ota(self):
        self.args.apply=True
        self.quiet(m.home,self.device,self.args,IDENTITY)
        path=next(Path(self.args.output).glob('*/backup.json'))
        backup=json.loads(path.read_text());backup['before'].pop('ota_hidden');m.write_json(path,backup)
        self.root.reset_mock();self.args.command='restore-home';self.args.backup=str(path)
        self.quiet(m.restore,self.device,self.args,IDENTITY)
        self.assertTrue(all(self.device.states[p]['hidden'] for p in m.OTA_PACKAGES))
        if self.root.called:
            self.assertFalse(any(k.startswith('DESIRED_OTA_') for k in self.root.call_args.args[3]))

    def test_ota_packages_rejected_in_custom_debloat_list(self):
        self.list.write_text(m.OTA_PACKAGES[0]+'\n')
        with self.assertRaises(m.Failure):m.packages(self.list)

    def test_imdb_hidden_and_original_visibility_restored(self):
        self.args.apply=True
        self.quiet(m.home,self.device,self.args,IDENTITY)
        self.assertTrue(self.device.states[m.IMDB]['hidden'])
        path=next(Path(self.args.output).glob('*/backup.json'))
        self.assertIs(json.loads(path.read_text())['before']['imdb_hidden'],False)
        self.args.command='restore-home';self.args.backup=str(path)
        self.quiet(m.restore,self.device,self.args,IDENTITY)
        self.assertFalse(self.device.states[m.IMDB]['hidden'])

    def test_legacy_backup_without_imdb_keeps_imdb_state(self):
        self.args.apply=True
        self.quiet(m.home,self.device,self.args,IDENTITY)
        path=next(Path(self.args.output).glob('*/backup.json'))
        backup=json.loads(path.read_text());backup['before'].pop('imdb_hidden');m.write_json(path,backup)
        self.args.command='restore-home';self.args.backup=str(path)
        self.quiet(m.restore,self.device,self.args,IDENTITY)
        self.assertTrue(self.device.states[m.IMDB]['hidden'])
        self.assertEqual(self.root.call_args.args[3]['DESIRED_IMDB'],-1)

    def test_absent_imdb_is_skipped(self):
        self.args.apply=True;self.device.states[m.IMDB]['installed']=False
        self.quiet(m.home,self.device,self.args,IDENTITY)
        self.assertEqual(self.root.call_args.args[3]['DESIRED_IMDB'],-1)

    def test_prime_tv_protected_and_shopping_in_default_list(self):
        packages=m.packages(m.ROOT/'manifests/remove-user0.txt')
        self.assertIn('com.amazon.firebat',packages)
        for name in ('com.amazon.alexashopping','com.amazon.shoptv.client','com.amazon.shoptv.firetv.client'):
            self.assertIn(name,packages)
        self.assertNotIn('com.amazon.amazonvideo.livingroom',packages)
        self.list.write_text('com.amazon.amazonvideo.livingroom\n')
        with self.assertRaises(m.Failure):m.packages(self.list)

    def test_missing_package_dump_returns_absent_state(self):
        device=m.Device('adb','TEST')
        with patch.object(device,'shell',return_value='Unable to find package: '+m.IMDB):
            state,_=device.package(m.IMDB)
        self.assertFalse(state['installed'])

    def test_backup_bound_to_hardware_identity_and_transport(self):
        path = self.path / 'backup.json'
        m.write_json(path, {'schema': 1, 'operation': 'home', 'identity': IDENTITY, 'serial': 'TEST'})
        m.read_backup(path, 'home', IDENTITY, 'TEST')
        with self.assertRaises(m.Failure):m.read_backup(path, 'debloat', IDENTITY, 'TEST')
        with self.assertRaises(m.Failure):m.read_backup(path, 'home', IDENTITY, 'OTHER')
        wrong = dict(IDENTITY, **{'ro.serialno': 'OTHER'})
        with self.assertRaises(m.Failure):m.read_backup(path, 'home', wrong, 'TEST')

    def test_cli_uses_default_root_and_backup_paths(self):
        with patch.object(m,'Device') as device, patch.object(m,'home') as home, \
             contextlib.redirect_stdout(io.StringIO()):
            device.return_value.identity.return_value = IDENTITY
            self.assertEqual(m.main(['--serial','TEST','home','--network-serial','192.0.2.1:5555','--apply']),0)
        args = home.call_args.args[1]
        self.assertEqual(args.root_binary,str(m.ROOT/'private-build/ghostlock_root'))
        self.assertEqual(args.output,str(m.ROOT/'private-backups'))
        self.assertEqual(args.root_profile,str(m.ROOT/'exploit/profiles/mantis-NS6711-5908.conf'))

    def test_cli_manual_paths_override_defaults(self):
        with patch.object(m,'Device') as device, patch.object(m,'home') as home:
            device.return_value.identity.return_value = IDENTITY
            self.assertEqual(m.main(['--serial','TEST','home','--root-binary','/custom/root',
                                     '--output','/custom/backups']),0)
        args = home.call_args.args[1]
        self.assertEqual(args.root_binary,'/custom/root')
        self.assertEqual(args.output,'/custom/backups')

    def test_cli_debloat_uses_default_backup_directory(self):
        with patch.object(m,'Device') as device, patch.object(m,'debloat') as debloat:
            device.return_value.identity.return_value = IDENTITY
            self.assertEqual(m.main(['--serial','TEST','debloat','--apply']),0)
        self.assertEqual(debloat.call_args.args[1].output,str(m.ROOT/'private-backups'))


if __name__ == '__main__':unittest.main()
