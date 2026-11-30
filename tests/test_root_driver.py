"""Run the shell transport against a fake ADB, never a device or a real exploit."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

spec=importlib.util.spec_from_file_location('root_driver',Path(__file__).resolve().parents[1]/'scripts/mantis.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
FAKE=r'''import json,os,shlex,shutil,sys
from pathlib import Path
path=Path(os.environ['FAKE_ADB_STATE']);s=json.loads(path.read_text())
a=sys.argv[1:];s['calls'].append(a);path.write_text(json.dumps(s))
if a==['devices','-l']:
 print('List of devices attached\nUSBTEST device usb:1-2 product:mantis\n192.0.2.1:5555 device product:mantis');raise SystemExit()
assert a[0]=='-s';serial=a[1];a=a[2:]
if a==['get-state']:print('device');raise SystemExit()
if a[0]=='push':shutil.copyfile(a[1],path.parent/Path(a[2]).name);raise SystemExit()
if a[0]=='pull':shutil.copyfile(path.parent/Path(a[1]).name,a[2]);raise SystemExit()
assert a[0]=='shell',a
a=a[1:]
if len(a)==1:
 command=a[0]
 if command.startswith('if [ -e '):
  if s.get('attempted'):print('tried')
  raise SystemExit()
 if 'nohup ./ghostlock_root' in command:
  s['attempted']=True;path.write_text(json.dumps(s))
  code=s.get('action_code',0)
  log='[ROOT] uid=0 exec-only SELinux=Enforcing\n[journal] complete\nROOT_ACTIONS='+('PASS' if code==0 else 'FAIL')+'\n[exec] ./device-root-actions.sh exited status='+str(code)+'\n'
  (path.parent/'root.log').write_text(log);raise SystemExit()
 a=shlex.split(command)
if a[0]=='getprop':
 props=s['properties'];value=props.get(a[1],'')
 if a[1]=='ro.serialno' and serial.endswith(':5555') and s.get('wrong_network'):value='DIFFERENT'
 print(value)
elif a[0]=='uname':print('4.4.120+' if a[1]=='-r' else 'armv7l')
elif a[0]=='id':print('2000')
elif a[0]=='getenforce':print('Enforcing')
elif a[0] in ('mkdir','chmod','touch'):pass
elif a[0]=='cat':
 print((path.parent/'root.log').read_text() if a[1].endswith('/root.log') else '12345678-1234-1234-1234-123456789abc')
elif a[-1]=='--check-profile':print('target=mantis-NS6711-5908-0011644900484 verification=live-root-verified-exact-build')
else:raise SystemExit('Unexpected ADB call: '+repr(a))
'''


class RootDriverTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name);self.run=self.path/'run';self.run.mkdir()
        self.adb=self.path/'adb';self.adb.write_text('#!'+sys.executable+'\n'+FAKE);self.adb.chmod(0o700)
        binary=bytearray(52);binary[:6]=b'\x7fELF\x01\x01';struct.pack_into('<H',binary,18,40)
        self.binary=self.path/'fixed-test-root';self.binary.write_bytes(binary+b'[ROOT] uid=0 exec-only SELinux=')
        self.state=self.path/'state.json'
        self.state.write_text(json.dumps({'properties':dict(m.EXPECTED,**{'ro.serialno':'SAME-HARDWARE'}),'calls':[]}))
        self.action=self.path/'action.sh';self.action.write_text('#!/system/bin/sh\n# mock action\n')
    def invoke(self,serial='USBTEST',**changes):
        state=json.loads(self.state.read_text());state.update(changes);self.state.write_text(json.dumps(state))
        args=['sh',str(m.ROOT/'scripts/run-home-root.sh'),'--adb',str(self.adb),'--serial',serial,
              '--network-serial','192.0.2.1:5555','--root-binary',str(self.binary),
              '--root-profile',str(m.ROOT/'exploit/profiles/mantis-NS6711-5908.conf'),
              '--action-script',str(self.action),'--run-dir',str(self.run)]
        return subprocess.run(args,env=dict(os.environ,FAKE_ADB_STATE=str(self.state)),capture_output=True,text=True,timeout=30)
    def test_usb_staging_matches_original_modes_and_exec_once(self):
        result=self.invoke();self.assertEqual(result.returncode,0,result.stdout+(self.run/'deploy.log').read_text())
        calls=json.loads(self.state.read_text())['calls']
        modes=[c[3:] for c in calls if len(c)>3 and c[2:4]==['shell','chmod']]
        self.assertTrue(any(c[1]=='700' and c[-1].endswith('/mantis.conf') for c in modes))
        self.assertTrue(any(c[1]=='755' and c[-1].endswith('/device-root-actions.sh') for c in modes))
        launches=[c for c in calls if len(c)>3 and 'nohup ./ghostlock_root' in c[-1]]
        self.assertEqual(len(launches),1);self.assertEqual(launches[0][1],'USBTEST')
        self.assertIn('--tries 1 --exec ./device-root-actions.sh',launches[0][-1])
        self.assertIn('ROOT_TRANSPORT=PASS',(self.run/'deploy.log').read_text())
    def test_wifi_only_rejected_before_staging(self):
        result=self.invoke(serial='192.0.2.1:5555');self.assertNotEqual(result.returncode,0)
        self.assertFalse(any('push' in c for c in json.loads(self.state.read_text())['calls']))
    def test_network_connection_must_be_same_hardware(self):
        result=self.invoke(wrong_network=True);self.assertNotEqual(result.returncode,0)
        self.assertIn('identity mismatch',(self.run/'deploy.log').read_text())
        self.assertFalse(any('push' in c for c in json.loads(self.state.read_text())['calls']))
    def test_existing_attempt_marker_blocks_relaunch(self):
        result=self.invoke(attempted=True);self.assertNotEqual(result.returncode,0)
        self.assertIn('already attempted',(self.run/'deploy.log').read_text())
    def test_action_error_keeps_root_log_and_reports_failure(self):
        result=self.invoke(action_code=1);self.assertNotEqual(result.returncode,0)
        self.assertIn('ROOT_ACTIONS=FAIL',(self.run/'root.log').read_text())
    def test_python_wrapper_embeds_config_and_uses_shell_runner(self):
        from unittest.mock import patch
        args=SimpleNamespace(adb='adb',serial='USBTEST',network_serial='192.0.2.1:5555',root_binary=str(self.binary),
                             root_profile=str(m.ROOT/'exploit/profiles/mantis-NS6711-5908.conf'))
        with patch.object(m.subprocess,'run') as run:
            m.root_home(None,args,self.run,{'TARGET_HOME':'-','BEFORE_STOCK':2})
        command=run.call_args[0][0];self.assertEqual(command[:2],['sh',str(m.ROOT/'scripts/run-home-root.sh')])
        self.assertIn('--network-serial',command)
        self.assertIn('TARGET_HOME=-\n',(self.run/'device-root-actions.sh').read_text())
        self.assertNotIn('. ./home.conf',(self.run/'device-root-actions.sh').read_text())


if __name__=='__main__':unittest.main()
