import importlib.util
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0, str(SCRIPTS))
import host_tools
spec = importlib.util.spec_from_file_location('setup_sdk', SCRIPTS/'setup-macos-sdk.py')
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class HostToolsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.config = self.root/'private-build/host-tools.json'
        self.patch(patch.object(host_tools, 'CONFIG', self.config))
        self.patch(patch.object(host_tools, 'ROOT', self.root))
        self.patch(patch.dict(os.environ, {}, clear=True))
        self.patch(patch.object(host_tools.shutil, 'which', return_value=None))

    def patch(self, value):
        value.start()
        self.addCleanup(value.stop)

    def sdk(self):
        paths = {}
        for name in ('adb','aapt','apksigner'):
            relative = 'platform-tools/adb' if name == 'adb' else 'build-tools/35.0.0/'+name
            p = self.root/'sdk'/relative
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('#!/bin/sh\nexit 0\n')
            p.chmod(0o700)
            paths[name] = str(p)
        return paths

    def test_existing_sdk_saved_and_found_without_environment_later(self):
        paths = self.sdk()
        with patch.dict(os.environ, {'MANTIS_SDK_DIR':str(self.root/'sdk')}):
            setup.main()
        self.assertEqual(json.loads(self.config.read_text()), paths)
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
        for name, path in paths.items():self.assertEqual(host_tools.find(name), path)

    def test_explicit_missing_path_is_rejected_without_fallback(self):
        setup.save(self.sdk())
        with self.assertRaises(ValueError):host_tools.find('aapt', '/missing/aapt')

    def test_stale_saved_path_is_not_used(self):
        setup.save({'aapt':str(self.root/'missing')})
        with self.assertRaises(ValueError):host_tools.find('aapt')

    def test_bootstrap_download_verifies_checksum_before_extraction(self):
        payload = b'fixture archive'
        sdk = self.root/'sdk'
        calls = []
        def run(command, **kwargs):
            calls.append(command)
            if command[0]=='ditto':
                manager = Path(command[-1])/'cmdline-tools/bin/sdkmanager'
                manager.parent.mkdir(parents=True)
                manager.write_text('#!/bin/sh\nexit 0\n')
                manager.chmod(0o700)
            if 'platform-tools' in command:self.sdk()
        with patch.dict(os.environ, {'MANTIS_SDK_DIR':str(sdk)}), \
             patch.object(setup, 'confirm', return_value=True), \
             patch.object(setup.platform, 'machine', return_value='arm64'), \
             patch.dict(setup.TOOLS, {'arm64':('https://example.invalid/tools.zip',hashlib.sha256(payload).hexdigest())}), \
             patch.object(setup.urllib.request, 'urlopen', return_value=io.BytesIO(payload)), \
             patch.object(setup.subprocess, 'run', side_effect=run):
            setup.main()
        self.assertTrue((sdk/'cmdline-tools/latest/bin/sdkmanager').exists())
        self.assertTrue(self.config.exists())
        self.assertEqual(len([c for c in calls if c[0]=='ditto']),1)

    def test_sdkmanager_installs_required_tools_and_records_them(self):
        sdk = self.root/'sdk'
        manager = sdk/'cmdline-tools/latest/bin/sdkmanager'
        manager.parent.mkdir(parents=True)
        manager.touch()
        calls = []
        def run(command, **kwargs):
            calls.append(command)
            if 'platform-tools' in command:self.sdk()
        with patch.dict(os.environ, {'MANTIS_SDK_DIR':str(sdk)}), \
             patch.object(setup, 'confirm', return_value=True), \
             patch.object(setup.subprocess, 'run', side_effect=run):
            setup.main()
        installs = [command for command in calls if 'platform-tools' in command]
        self.assertEqual(len(installs), 1)
        self.assertIn('build-tools;35.0.0', installs[0])
        self.assertTrue(any('--licenses' in command for command in calls))
        self.assertEqual(host_tools.find('adb'),str(sdk/'platform-tools/adb'))
        self.assertFalse(any('devices' in command or 'shell' in command for command in calls))
