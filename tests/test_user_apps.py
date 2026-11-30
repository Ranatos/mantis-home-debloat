import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('user_apps',Path(__file__).resolve().parents[1]/'scripts/user-apps.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class UserAppsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        entries=[]
        for name in ('base.apk','split.apk'):
            path=self.root/name;path.write_bytes(name.encode())
            entries.append({'path':name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
        self.data={'schema':1,'kind':'user-apks','status':'complete','apps':[{'package':'example.app','apks':entries}]}
        self.path=self.root/'manifest.json';self.path.write_text(json.dumps(self.data))
        self.args=SimpleNamespace(manifest=str(self.path),apply=False,adb='adb',serial='TEST')
    def test_preview_installs_nothing(self):
        with patch.object(m,'run') as run:m.restore(self.args)
        run.assert_not_called()
    def test_restore_keeps_splits_and_does_not_resign_or_uninstall(self):
        self.args.apply=True
        with patch.object(m,'run',return_value='Success') as run:m.restore(self.args)
        command=run.call_args[0][0]
        self.assertIn('install-multiple',command)
        self.assertNotIn('uninstall',command)
        self.assertEqual(len([x for x in command if str(x).endswith('.apk')]),2)
    def test_all_checksums_checked_before_first_install(self):
        (self.root/'split.apk').write_bytes(b'changed');self.args.apply=True
        with patch.object(m,'run') as run:
            with self.assertRaises(ValueError):m.restore(self.args)
        run.assert_not_called()
    def test_incomplete_backup_cannot_be_restored_as_complete(self):
        self.data['status']='incomplete';self.path.write_text(json.dumps(self.data))
        with self.assertRaises(ValueError):m.restore(self.args)
