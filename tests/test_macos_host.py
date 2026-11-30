"""Exercise host setup without downloads, disk mounts, or an ADB connection."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class MacHostTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        scripts = self.root / 'scripts'
        scripts.mkdir()
        (scripts / 'setup-macos-sdk.py').write_text('print("DEPLOY_TOOLS=PASS (fixture)")\n')
        self.script = scripts / 'setup-macos-host.sh'
        shutil.copy2(ROOT / 'scripts/setup-macos-host.sh', self.script)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.tool('uname', 'case "$1" in -s) echo Darwin;; -m) echo arm64;; esac')
        self.tool('xcode-select', 'exit 0')
        self.tool('hdiutil', '''echo "$1" >> "$MOUNT_LOG"
if [ "$1" = attach ]; then
  while [ "$1" != -mountpoint ]; do shift; done
  cp -R "$MOCK_NDK" "$2/AndroidNDK16248370.app"
fi''')
        self.tool('ditto', 'cp -R "$1" "$2"')
        # Record build arguments and verify the macOS-only sha256sum adapter.
        (scripts / 'build-ghostlock.sh').write_text('''#!/bin/sh
set -eu
printf '%s\\n' "$@" > "$BUILD_ARGS"
printf abc | sha256sum > "$BUILD_HASH"
''')
        self.ndk = self.root / 'existing ndk'
        (self.ndk / 'source.properties').parent.mkdir()
        (self.ndk / 'source.properties').write_text('Pkg.Revision = 30.0.16248370\n')
        compiler = self.ndk / 'toolchains/llvm/prebuilt/darwin-x86_64/bin/armv7a-linux-androideabi24-clang'
        compiler.parent.mkdir(parents=True)
        compiler.write_text('#!/bin/sh\nexit 0\n')
        compiler.chmod(0o700)
        self.env = dict(os.environ, PATH=str(self.bin)+os.pathsep+os.environ['PATH'],
                        MANTIS_NDK_DIR=str(self.ndk), XDG_CACHE_HOME=str(self.root/'cache'),
                        BUILD_ARGS=str(self.root/'args'), BUILD_HASH=str(self.root/'hash'),
                        MOUNT_LOG=str(self.root/'mounts'))

    def tool(self, name, body):
        p = self.bin / name
        p.write_text('#!/bin/sh\nset -eu\n'+body+'\n')
        p.chmod(0o700)

    def run_setup(self, answers='y\n'):
        return subprocess.run(['sh', str(self.script)], input=answers, text=True,
                              capture_output=True, env=self.env)

    def test_existing_ndk_and_sha_adapter(self):
        result = self.run_setup()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root/'args').read_text().splitlines(), [str(self.ndk), 'darwin-x86_64'])
        self.assertTrue((self.root/'hash').read_text().startswith('ba7816bf8f01cfea'))
        self.assertFalse(list((self.root/'private-build').glob('macos-tools.*')))
        self.assertFalse((self.root/'mounts').exists())

    def test_invalid_explicit_ndk_does_not_download(self):
        self.env['MANTIS_NDK_DIR'] = str(self.root/'missing')
        result = self.run_setup()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('MANTIS_NDK_DIR must point', result.stderr)
        self.assertFalse((self.root/'args').exists())

    def test_declining_build_does_not_build(self):
        result = self.run_setup('n\n')
        self.assertEqual(result.returncode, 0)
        self.assertIn('ROOT_BUILD=SKIPPED', result.stdout)
        self.assertFalse((self.root/'args').exists())

    def prepare_download(self):
        self.env.pop('MANTIS_NDK_DIR')
        # Tiny fixture instead of Google's 1 GB payload; all checksum logic remains.
        content = self.script.read_text().replace('NDK_BYTES=1072970961', 'NDK_BYTES=3')
        content = content.replace('NDK_SHA1=48591224b6657f46eebbc9d95d4af09bbed8d107',
                                  'NDK_SHA1=a9993e364706816aba3e25717850c26c9cd0d89d')
        self.script.write_text(content)
        self.tool('curl', '''while [ "$1" != --output ]; do shift; done
printf abc > "$2"''')
        app = self.root/'mockapp/Contents/NDK'
        app.parent.mkdir(parents=True)
        shutil.copytree(self.ndk, app)
        self.env['MOCK_NDK'] = str(app.parent.parent)

    def test_download_mount_copy_detach_and_build(self):
        self.prepare_download()
        result = self.run_setup('y\ny\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root/'mounts').read_text().splitlines(), ['attach', 'detach'])
        installed = self.root/'cache/firetv-mantis-standalone/android-ndk-r30'
        self.assertTrue((installed/'source.properties').exists())
        self.assertEqual((self.root/'args').read_text().splitlines(), [str(installed), 'darwin-x86_64'])
        self.assertFalse(list(installed.parent.glob('.ndk-stage.*')))

    def test_dmg_with_wrong_revision_is_detached_without_building(self):
        self.prepare_download()
        (Path(self.env['MOCK_NDK'])/'Contents/NDK/source.properties').write_text(
            'Pkg.Revision = 29.0.0\n')
        result = self.run_setup('y\ny\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('no valid macOS NDK r30', result.stderr)
        self.assertEqual((self.root/'mounts').read_text().splitlines(), ['attach', 'detach'])
        self.assertFalse((self.root/'args').exists())

    def test_bad_checksum_never_mounts_or_builds(self):
        self.prepare_download()
        self.tool('curl', '''while [ "$1" != --output ]; do shift; done
printf bad > "$2"''')
        result = self.run_setup('y\ny\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('checksum mismatch', result.stderr)
        self.assertFalse((self.root/'mounts').exists())
        self.assertFalse((self.root/'args').exists())


if __name__ == '__main__':
    unittest.main()
