"""Exercise staging and root-result handling without a device or exploit execution."""
import contextlib
import importlib.util
import io
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('root_driver',Path(__file__).resolve().parents[1]/'scripts/mantis.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
BOOT='12345678-1234-1234-1234-123456789abc'
ROOT='[ROOT] uid=0 exec-only SELinux=Enforcing\n'
SUCCESS=ROOT+'ROOT_HOME=PASS\n[exec] ./device-home-actions.sh exited status=0'


class StagingDevice:
    def __init__(self,serial,log=SUCCESS):
        self.serial=serial;self.log=log;self.calls=[];self.files={}
    def run(self,*args,**kwargs):
        self.calls.append(args)
        if args[0]=='push':self.files[args[2]]=Path(args[1]).read_bytes()
        elif args[0]=='pull':Path(args[2]).write_bytes(self.files[args[1]])
        elif args[0]!='shell':raise AssertionError(args)
        return ''
    def shell(self,*args,**kwargs):
        self.calls.append(args)
        if args==('cat','/proc/sys/kernel/random/boot_id'):return BOOT
        if args[0]=='sh':return ''
        if args[0] in ('mkdir','chmod','touch'):return ''
        if args[0]=='ls':return 'staged permissions'
        if args[-1]=='--check-profile':return 'target=mantis-NS6711-5908-0011644900484 verification=live-root-verified-exact-build'
        if args[0]=='cat' and args[1].endswith('/root.log'):return self.log
        if args==('id','-u'):return '2000'
        if args==('getenforce',):return 'Enforcing'
        raise AssertionError(args)


class RootDriverTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name);self.binary=self.path/'root';self.binary.write_bytes(b'mock binary')
        self.config={'TARGET_HOME':'-','OLD_HOME':'-', 'BEFORE_STOCK':2,'DESIRED_STOCK':2,
                     'BEFORE_HIDDEN':1,'DESIRED_HIDDEN':1}
    def invoke(self,serial,row,log=SUCCESS):
        device=StagingDevice(serial,log)
        args=SimpleNamespace(root_binary=str(self.binary),root_profile=str(m.ROOT/'exploit/profiles/mantis-NS6711-5908.conf'),adb='adb',serial=serial)
        with patch.object(m.subprocess,'run'),patch.object(m.subprocess,'check_output',return_value='List of devices attached\n'+row+'\n'),contextlib.redirect_stdout(io.StringIO()):
            m.root_home(device,args,self.path,self.config)
        return device
    def test_wifi_stages_readable_action_and_config_and_runs_once(self):
        device=self.invoke('192.0.2.1:5555','192.0.2.1:5555 device product:mantis')
        chmod=[c for c in device.calls if c[0]=='chmod']
        self.assertTrue(any(c[1]=='755' and c[-1].endswith('/device-home-actions.sh') for c in chmod))
        self.assertTrue(any(c[1]=='644' and any(p.endswith('/home.conf') for p in c[2:]) for c in chmod))
        launches=[c for c in device.calls if c[0]=='shell' and 'nohup' in c[1]]
        self.assertEqual(len(launches),1)
        self.assertIn('--tries 1',launches[0][1])
    def test_usb_still_supported(self):
        self.invoke('USBTEST','USBTEST device usb:1-2 product:mantis')
    def test_unauthorized_transport_rejected(self):
        with self.assertRaisesRegex(m.Failure,'authorized ADB'):
            self.invoke('192.0.2.1:5555','192.0.2.1:5555 unauthorized')
    def test_action_failure_is_distinct_from_root_failure(self):
        with self.assertRaisesRegex(m.Failure,'obtained root, but the HOME action'):
            self.invoke('192.0.2.1:5555','192.0.2.1:5555 device',ROOT+'sh: Permission denied\n[exec] ./device-home-actions.sh exited status=127')
    def test_failed_read_slot_is_reported_as_root_failure(self):
        with self.assertRaisesRegex(m.Failure,'did not report root success'):
            self.invoke('192.0.2.1:5555','192.0.2.1:5555 device','[-] preloaded read slot failed value=00000000 errno=0')


if __name__=='__main__':unittest.main()
