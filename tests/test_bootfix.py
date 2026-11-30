import contextlib
import importlib.util
import io
import hashlib
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import bootfix
import mantis


class FakeDevice:
    def __init__(self, *args):
        self.calls=[]
        self.values={'enabled_accessibility_services':'example.reader/.Service', 'accessibility_enabled':'1',
                     'bootanim.real_home_ready':'null'}
        self.fail = False
        self.normalize = False
        self.drop_service = False
        self.missing_receiver = False
        self.signal_fails = False
    def identity(self):return dict(mantis.EXPECTED, **{'ro.serialno':'TEST'})
    def run(self, *args, **kwargs):
        self.calls.append(args)
        if self.fail:raise mantis.Failure('INSTALL_FAILED_UPDATE_INCOMPATIBLE')
        return 'Success'
    def shell(self, *args):
        self.calls.append(args)
        if args[:2]==('dumpsys','package'):
            receiver='' if self.missing_receiver else 'com.mantis.bootfix/.BootReceiver android.intent.action.BOOT_COMPLETED'
            return receiver+'\nandroid.permission.WRITE_SECURE_SETTINGS: granted=true'
        if args[:3]==('am','start','-W'):
            self.values['bootanim.real_home_ready']='0' if self.signal_fails else '1'
            return 'Starting: Intent'
        if args[0]=='settings':
            command=args[3];key=args[5]
            if command=='get':return self.values[key]
            if command=='put':
                self.values[key]=args[6]
                if key=='enabled_accessibility_services' and self.normalize:
                    self.values[key]=':'.join(reversed([mantis.component(v) for v in bootfix.services(args[6])]))
                if key=='enabled_accessibility_services' and self.drop_service and 'com.mantis.bootfix' in args[6]:
                    self.values[key]='example.reader/.Service'
            if command=='delete':self.values[key]='null'
        return ''


class BootfixTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name);self.apk=self.path/'bootfix.apk';self.apk.write_bytes(b'test fixture')
        self.device=FakeDevice();self.original=dict(self.device.values)
        timer=patch.object(bootfix,'READBACK_TIMEOUT',0);timer.start();self.addCleanup(timer.stop)
    def invoke(self, apply=False):
        argv=['--serial','TEST','--apk',str(self.apk),'--output',str(self.path/'backups')]
        if apply:argv+=['--apply']
        with patch.object(bootfix,'find_aapt',return_value='aapt'), patch.object(mantis,'Device',return_value=self.device), patch.object(bootfix.subprocess,'check_output',return_value="package: name='com.mantis.bootfix' versionCode='2'"), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return bootfix.main(argv)
    def test_pinned_download_is_checked_before_cache_is_written(self):
        payload=b'upstream-test-apk'
        with patch.object(mantis,'ROOT',self.path),patch.object(bootfix,'find_aapt',return_value='aapt'), \
             patch.object(bootfix,'UPSTREAM_APK_SHA256',hashlib.sha256(payload).hexdigest()), \
             patch.object(bootfix.urllib.request,'urlopen',return_value=io.BytesIO(payload)) as fetch, \
             patch.object(bootfix.subprocess,'check_output',return_value="package: name='com.mantis.bootfix' versionCode='2'"):
            apk,aapt=bootfix.prepare_apk()
            self.assertEqual(apk.read_bytes(),payload)
            self.assertEqual(fetch.call_args[0][0],bootfix.UPSTREAM_APK_URL)

    def test_invalid_upstream_download_is_not_installed_or_cached(self):
        with patch.object(mantis,'ROOT',self.path),patch.object(bootfix,'find_aapt',return_value='aapt'), \
             patch.object(bootfix.urllib.request,'urlopen',return_value=io.BytesIO(b'wrong-file')):
            with self.assertRaisesRegex(ValueError,'checksum mismatch'):bootfix.prepare_apk()
        self.assertFalse((self.path/'private-build/bootfix-upstream/bootfix.apk').exists())

    def test_merge_preserves_others_and_no_duplicate(self):
        self.assertEqual(bootfix.merge_services('null'),bootfix.SERVICE)
        value='example.reader/.Service:com.mantis.bootfix/com.mantis.bootfix.BootService'
        self.assertEqual(bootfix.merge_services(value),value)
    def test_preview_does_not_write_or_install(self):
        self.assertEqual(self.invoke(),0)
        self.assertFalse((self.path/'backups').exists())
        self.assertFalse(any(c[0]=='install' or c[0]=='pm' or 'put' in c for c in self.device.calls))
    def test_apply_and_restore_preserve_existing_accessibility(self):
        self.assertEqual(self.invoke(True),0)
        self.assertEqual(self.device.values['enabled_accessibility_services'],'example.reader/.Service:'+bootfix.SERVICE)
        backup=next((self.path/'backups').glob('*/backup.json'))
        with patch.object(mantis,'Device',return_value=self.device),contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(bootfix.main(['--serial','TEST','--restore',str(backup),'--apply']),0)
        self.assertEqual(self.device.values,self.original)
        self.assertFalse(any('uninstall' in c or 'force-stop' in c for c in self.device.calls))
    def test_equivalent_service_names_and_order_are_accepted(self):
        self.device.normalize=True
        self.assertEqual(self.invoke(True),0)
        self.assertEqual(bootfix.service_set(self.device.values['enabled_accessibility_services']),
                         bootfix.service_set('example.reader/.Service:'+bootfix.SERVICE))

    def test_missing_service_uses_upstream_fallback_and_restores_accessibility(self):
        self.device.drop_service=True
        self.assertEqual(self.invoke(True),0)
        import json
        data=json.loads(next((self.path/'backups').glob('*/backup.json')).read_text())
        self.assertEqual(data['readback']['actual_services'],'example.reader/.Service')
        self.assertIn(bootfix.SERVICE,data['readback']['expected_services'])
        self.assertEqual(data['status'],'complete')
        self.assertEqual(data['mode'],'boot-receiver')
        self.assertEqual(self.device.values['enabled_accessibility_services'],self.original['enabled_accessibility_services'])
        self.assertEqual(self.device.values['accessibility_enabled'],self.original['accessibility_enabled'])
        self.assertEqual(data['boot_signal']['home_ready'],'1')

    def test_fallback_cannot_succeed_without_registered_boot_receiver(self):
        self.device.drop_service=True;self.device.missing_receiver=True
        self.assertEqual(self.invoke(True),1)
        self.assertEqual(self.device.values,self.original)

    def test_failed_boot_signal_is_not_reported_as_success(self):
        self.device.signal_fails=True
        self.assertEqual(self.invoke(True),1)
        self.assertEqual(self.device.values,self.original)

    def test_rejected_install_restores_settings_and_never_uninstalls(self):
        self.device.fail=True
        self.assertEqual(self.invoke(True),1)
        self.assertEqual(self.device.values,self.original)
        self.assertFalse(any('uninstall' in c for c in self.device.calls))


if __name__=='__main__':unittest.main()
