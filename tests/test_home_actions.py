"""Exercise the device action transaction with fake Android commands, never a real device."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import mantis

FAKE = '''import json,os,sys
from pathlib import Path
statefile=Path(os.environ['MOCK_STATE']);s=json.loads(statefile.read_text())
name=Path(sys.argv[0]).name;args=sys.argv[1:]
def save():statefile.write_text(json.dumps(s))
if name=='id':print('0')
elif name=='getenforce':print('Enforcing')
elif name=='getprop':print(s['properties'].get(args[0],''))
elif name=='uname':print('4.4.120+' if args==['-r'] else 'armv7l')
elif name=='pm':
 if args[:2]==['list','packages']:print('package:com.amazon.tv.launcher\\npackage:com.amazon.tv.settings.v2\\npackage:com.android.bluetooth'+('\\npackage:com.aurora.store' if s.get('aurora',True) else ''))
 else:
  s['mutations'].append([name]+args)
  target=args[-1]
  if target in s.get('ota',{}):
   s['ota'][target]=args[0]=='hide'
   if target==s.get('reject_ota') and not s.get('rejected_ota'):
    s['rejected_ota']=True;save();raise SystemExit(1)
  elif target=='com.imdb.livingroom.firetv':s['imdb_hidden']=args[0]=='hide'
  elif target=='com.amazon.firehomestarter':s['hidden']=args[0]=='hide'
  elif target=='com.amazon.venezia':s['store_hidden']=args[0]=='hide'
  elif target=='com.amazon.tv.launcher/.ui.HomeActivity_vNext':s['component']={'default-state':0,'enable':1,'disable':2}[args[0]]
  else:raise SystemExit('unexpected package mutation')
  save();print('new state')
elif name=='cmd':
 if args[:2]==['package','resolve-activity']:print(s['home'])
 elif args[:2]==['package','set-home-activity']:
  s['mutations'].append([name]+args)
  if args[-1]==s.get('reject_target') and not s.get('rejected'):
   s['rejected']=True;save();raise SystemExit(1)
  s['home']=args[-1];save();print('Success')
 else:raise SystemExit('unexpected command')
elif name=='dumpsys':
 if args[-1] in s.get('ota',{}):print('    User 0: installed=true hidden='+str(s['ota'][args[-1]]).lower()+' enabled=3')
 elif args[-1]=='com.imdb.livingroom.firetv':print('    User 0: installed=true hidden='+str(s.get('imdb_hidden',False)).lower()+' enabled=0')
 elif args[-1]=='com.amazon.venezia':print('    User 0: installed=true hidden='+str(s.get('store_hidden',False)).lower()+' enabled=0')
 elif args[-1]=='com.amazon.firehomestarter':print('    User 0: installed=true hidden='+str(s['hidden']).lower()+' enabled=0')
 elif args[-1]=='com.amazon.tv.launcher':
  print('    User 0: installed=true hidden=false enabled=0')
  if s['component']==2:print('      disabledComponents:\\n        com.amazon.tv.launcher.ui.HomeActivity_vNext')
  elif s['component']==1:print('      enabledComponents:\\n        com.amazon.tv.launcher.ui.HomeActivity_vNext')
 else:raise SystemExit('unexpected dump')
else:raise SystemExit('unexpected tool')
'''


class HomeActionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name);self.bin = self.path / 'bin';self.bin.mkdir()
        for name in ('id','getenforce','getprop','uname','pm','cmd','dumpsys'):
            p=self.bin/name;p.write_text('#!'+sys.executable+'\n'+FAKE);p.chmod(0o700)
        self.state = self.path/'state.json'
        self.initial = {'properties':dict(mantis.EXPECTED),'component':0,'hidden':False,
                        'home':'com.amazon.tv.launcher/com.amazon.tv.launcher.ui.HomeActivity_vNext','mutations':[], 'ota':dict.fromkeys(mantis.OTA_PACKAGES,False)}
        self.state.write_text(json.dumps(self.initial))
        self.env = dict(os.environ, PATH=str(self.bin)+os.pathsep+os.environ['PATH'], MOCK_STATE=str(self.state))

    def run_action(self, **overrides):
        values={'TARGET_HOME':'example.launcher/example.launcher.Home','OLD_HOME':self.initial['home'],
                'BEFORE_STOCK':0,'BEFORE_HIDDEN':0,'DESIRED_STOCK':2,'DESIRED_HIDDEN':1}
        values.update(overrides)
        body=(mantis.ROOT/'scripts/device-home-actions.sh').read_text().split('\n',1)[1]
        action=self.path/'device-root-actions.sh'
        action.write_text('#!/system/bin/sh\n'+''.join(k+'='+shlex.quote(str(v))+'\n' for k,v in values.items())+body)
        return subprocess.run(['sh',str(action)],cwd=self.path,env=self.env,capture_output=True,text=True)

    def test_home_changes_only_home_component_starter_and_preference(self):
        result=self.run_action();self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('ROOT_ACTIONS=PASS',result.stdout)
        state=json.loads(self.state.read_text())
        self.assertEqual(state['component'],2);self.assertTrue(state['hidden'])
        self.assertEqual(len(state['mutations']),3)
        self.assertTrue(all(row[0] in ('pm','cmd') for row in state['mutations']))
        self.assertFalse(any('install' in row or 'uninstall' in row for row in state['mutations']))

    def test_failed_home_preference_restores_original_component_and_starter(self):
        state=dict(self.initial,reject_target='example.launcher/example.launcher.Home')
        self.state.write_text(json.dumps(state))
        result=self.run_action();self.assertNotEqual(result.returncode,0)
        self.assertIn('ROOT_ROLLBACK=PASS',result.stdout)
        state=json.loads(self.state.read_text())
        self.assertEqual(state['component'],0);self.assertFalse(state['hidden'])
        self.assertEqual(state['home'],self.initial['home'])

    def test_restore_home_returns_to_recorded_state(self):
        self.assertEqual(self.run_action().returncode,0)
        result=self.run_action(TARGET_HOME=self.initial['home'],OLD_HOME='example.launcher/example.launcher.Home',
                               BEFORE_STOCK=2,BEFORE_HIDDEN=1,DESIRED_STOCK=0,DESIRED_HIDDEN=0)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        state=json.loads(self.state.read_text())
        self.assertEqual(state['component'],0);self.assertFalse(state['hidden'])

    def test_native_choice_never_writes_preference(self):
        result=self.run_action(TARGET_HOME='-')
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        state=json.loads(self.state.read_text())
        self.assertEqual(state['home'],self.initial['home'])
        self.assertEqual(len(state['mutations']),2)
        self.assertTrue(all(row[0]=='pm' for row in state['mutations']))

    def test_aurora_replacement_hides_store_and_rolls_it_back_on_failure(self):
        state=dict(self.initial,reject_target='example.launcher/example.launcher.Home',store_hidden=False)
        self.state.write_text(json.dumps(state))
        result=self.run_action(BEFORE_STORE=0,DESIRED_STORE=1)
        self.assertNotEqual(result.returncode,0)
        self.assertFalse(json.loads(self.state.read_text())['store_hidden'])

    def test_store_is_never_hidden_without_installed_aurora(self):
        state=dict(self.initial,aurora=False);self.state.write_text(json.dumps(state))
        result=self.run_action(BEFORE_STORE=0,DESIRED_STORE=1)
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(json.loads(self.state.read_text())['mutations'],[])

    def test_keep_store_unhides_previously_hidden_store(self):
        state=dict(self.initial,store_hidden=True);self.state.write_text(json.dumps(state))
        result=self.run_action(BEFORE_STORE=1,DESIRED_STORE=0)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertFalse(json.loads(self.state.read_text())['store_hidden'])

    def ota_plan(self, before=None, desired=None):
        before=before or dict.fromkeys(mantis.OTA_PACKAGES,False)
        desired=desired or dict.fromkeys(mantis.OTA_PACKAGES,True)
        return mantis.ota_config(before,desired)

    def test_ota_hidden_in_same_transaction_and_restored_to_mixed_states(self):
        before=dict.fromkeys(mantis.OTA_PACKAGES,False);before[mantis.OTA_PACKAGES[0]]=True
        state=dict(self.initial,ota=before);self.state.write_text(json.dumps(state))
        result=self.run_action(**self.ota_plan(before))
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        state=json.loads(self.state.read_text());self.assertTrue(all(state['ota'].values()))
        self.assertEqual(len([c for c in state['mutations'] if c[-1] in mantis.OTA_PACKAGES]),2)
        result=self.run_action(BEFORE_STOCK=2,BEFORE_HIDDEN=1,DESIRED_STOCK=0,DESIRED_HIDDEN=0,
                               **self.ota_plan(dict.fromkeys(mantis.OTA_PACKAGES,True),before))
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertEqual(json.loads(self.state.read_text())['ota'],before)

    def test_ota_rolls_back_if_later_home_change_fails(self):
        state=dict(self.initial,reject_target='example.launcher/example.launcher.Home')
        self.state.write_text(json.dumps(state))
        result=self.run_action(**self.ota_plan())
        self.assertNotEqual(result.returncode,0)
        self.assertIn('ROOT_ROLLBACK=PASS',result.stdout)
        self.assertFalse(any(json.loads(self.state.read_text())['ota'].values()))

    def test_partial_ota_failure_rolls_back_without_home_changes(self):
        state=dict(self.initial,reject_ota=mantis.OTA_PACKAGES[1]);self.state.write_text(json.dumps(state))
        result=self.run_action(**self.ota_plan())
        self.assertNotEqual(result.returncode,0)
        state=json.loads(self.state.read_text())
        self.assertFalse(any(state['ota'].values()));self.assertEqual(state['component'],0)
        self.assertIn('ROOT_ROLLBACK=PASS',result.stdout)

    def test_imdb_hide_restore_and_rollback(self):
        result=self.run_action(BEFORE_IMDB=0,DESIRED_IMDB=1)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertTrue(json.loads(self.state.read_text())['imdb_hidden'])
        result=self.run_action(BEFORE_STOCK=2,DESIRED_STOCK=0,BEFORE_HIDDEN=1,DESIRED_HIDDEN=0,
                               BEFORE_IMDB=1,DESIRED_IMDB=0)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertFalse(json.loads(self.state.read_text())['imdb_hidden'])
        state=dict(self.initial,reject_target='example.launcher/example.launcher.Home')
        self.state.write_text(json.dumps(state))
        result=self.run_action(BEFORE_IMDB=0,DESIRED_IMDB=1)
        self.assertNotEqual(result.returncode,0)
        self.assertFalse(json.loads(self.state.read_text())['imdb_hidden'])
        self.assertIn('ROOT_ROLLBACK=PASS',result.stdout)

    def test_wrong_firmware_never_changes_packages(self):
        state=json.loads(self.state.read_text());state['properties']['ro.build.id']='OTHER'
        self.state.write_text(json.dumps(state))
        result=self.run_action();self.assertNotEqual(result.returncode,0)
        self.assertIn('identity-ro.build.id',result.stdout)
        self.assertEqual(json.loads(self.state.read_text())['mutations'],[])


if __name__=='__main__':unittest.main()
