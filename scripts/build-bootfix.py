#!/usr/bin/env python3
"""Build pinned upstream Bootfix with an existing signing key; never install it."""
import argparse
from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
PIN = 'c6c0e097d5981cee322876b6d254a906345a2823'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--sdk', default=os.environ.get('ANDROID_HOME'))
    p.add_argument('--keystore', required=True)
    p.add_argument('--alias', required=True)
    args = p.parse_args()
    if not args.sdk or not Path(args.keystore).is_file():p.error('Provide SDK and an existing keystore')
    for key in ('BOOTFIX_STORE_PASSWORD', 'BOOTFIX_KEY_PASSWORD'):
        if not os.environ.get(key):p.error('Set ' + key)
    source = ROOT / 'bootfix/upstream'
    if subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip() != PIN:
        p.error('Bootfix source differs from the reviewed pinned commit')
    if subprocess.check_output(['git', '-C', str(source), 'status', '--porcelain'], text=True).strip():
        p.error('Bootfix source has local changes')
    sdk = Path(args.sdk).resolve();tools = sdk / 'build-tools/35.0.0';android = sdk / 'platforms/android-35/android.jar'
    out = ROOT / 'private-build/bootfix';out.mkdir(parents=True, exist_ok=True)
    for name in ('gen', 'obj', 'dex'):(out/name).mkdir(exist_ok=True)
    def run(*cmd, **kwargs):subprocess.run([str(x) for x in cmd], check=True, **kwargs)
    run(tools/'aapt', 'package', '-f', '-m', '-J', out/'gen', '-M', source/'AndroidManifest.xml',
        '-S', source/'res', '-I', android, '-F', out/'unaligned.apk')
    java = Path(os.environ['JAVA_HOME'])/'bin/javac' if os.environ.get('JAVA_HOME') else 'javac'
    files = sorted((source/'src').rglob('*.java')) + sorted((out/'gen').rglob('*.java'))
    run(java, '-source', '8', '-target', '8', '-bootclasspath', android, '-classpath', android,
        '-d', out/'obj', *files)
    run(tools/'d8', '--min-api', '22', '--lib', android, '--output', out/'dex', *sorted((out/'obj').rglob('*.class')))
    run('zip', '-uj', out/'unaligned.apk', 'classes.dex', cwd=out/'dex')
    run(tools/'zipalign', '-f', '4', out/'unaligned.apk', out/'unsigned.apk')
    run(tools/'apksigner', 'sign', '--ks', Path(args.keystore).resolve(), '--ks-key-alias', args.alias,
        '--ks-pass', 'env:BOOTFIX_STORE_PASSWORD', '--key-pass', 'env:BOOTFIX_KEY_PASSWORD',
        '--v1-signing-enabled', 'true', '--v2-signing-enabled', 'true', '--out', out/'bootfix.apk', out/'unsigned.apk')
    run(tools/'apksigner', 'verify', '--min-sdk-version', '22', out/'bootfix.apk')
    print(out/'bootfix.apk')


if __name__ == '__main__':
    try:main()
    except (OSError, subprocess.SubprocessError) as error:sys.exit(str(error))
