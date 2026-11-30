#!/usr/bin/env python3
"""Prepare ADB/aapt/apksigner locally; never connect to a device."""
import hashlib
import json
import os
import platform
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import host_tools

# Pinned Google command-line tools, revision 22.0.
TOOLS = {
    'x86_64': ('https://dl.google.com/android/repository/commandlinetools-mac_x86_64-15859902_latest.zip',
               'c5a6378ab5cf7e0d5701921405115befff13e9ff7417fb588389338f8bd050f3'),
    'arm64': ('https://dl.google.com/android/repository/commandlinetools-mac_arm64-15859902_latest.zip',
              '835b62a26162b229b441d1f6d4680383815a270809eb33522c0d480fa5002c4e'),
}


def confirm(message):
    return input(message + ' [y/N] ').strip().lower() in ('y', 'yes')


def validate(tools):
    for name in ('adb', 'aapt', 'apksigner'):
        subprocess.run([tools[name], 'version'], check=True, stdout=subprocess.DEVNULL)


def save(tools):
    host_tools.CONFIG.parent.mkdir(parents=True, exist_ok=True)
    temporary = host_tools.CONFIG.with_suffix('.tmp')
    temporary.write_text(json.dumps(tools, indent=2)+'\n')
    temporary.chmod(0o600)
    temporary.replace(host_tools.CONFIG)


def main():
    tools = {}
    for name in ('adb', 'aapt', 'apksigner'):
        try:tools[name] = host_tools.find(name)
        except ValueError:pass
    if len(tools) == 3:
        validate(tools)
        save(tools)
        print('DEPLOY_TOOLS=PASS (existing tools recorded)')
        return
    # sdkmanager and apksigner require Java; a JDK is a host prerequisite.
    subprocess.run(['java', '-version'], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    sdk = Path(os.environ.get('MANTIS_SDK_DIR') or os.environ.get('ANDROID_HOME') or
               os.environ.get('ANDROID_SDK_ROOT') or str(host_tools.ROOT/'private-build/android-sdk')).expanduser().resolve()
    manager = sdk/'cmdline-tools/latest/bin/sdkmanager'
    if not manager.is_file():
        found = shutil.which('sdkmanager')
        if found:manager = Path(found).resolve()
    if not confirm('Install missing Android platform-tools/build-tools 35.0.0 into '+str(sdk)+'?'):
        raise ValueError('SETUP_CANCELLED=sdk; deployment tools have not been prepared')
    sdk.mkdir(parents=True, exist_ok=True)
    host_tools.CONFIG.parent.mkdir(parents=True, exist_ok=True)
    if not manager.is_file():
        with tempfile.TemporaryDirectory(prefix='sdk-download-', dir=host_tools.ROOT/'private-build') as temp:
            archive = Path(temp)/'tools.zip'
            print('Downloading pinned Google SDK command-line tools…', flush=True)
            tools_url, tools_sha256 = TOOLS[platform.machine()]
            with urllib.request.urlopen(tools_url, timeout=60) as response, archive.open('wb') as output:
                shutil.copyfileobj(response, output)
            if hashlib.sha256(archive.read_bytes()).hexdigest() != tools_sha256:
                raise ValueError('SDK command-line tools checksum mismatch')
            # ditto preserves executable modes in Google's macOS ZIP.
            subprocess.run(['ditto', '-x', '-k', str(archive), temp], check=True)
            destination = sdk/'cmdline-tools/latest'
            if destination.exists():raise ValueError('Invalid existing cmdline-tools/latest; inspect it first')
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(Path(temp)/'cmdline-tools'), str(destination))
            manager = destination/'bin/sdkmanager'
    # License prompts are presented to the user, never accepted automatically.
    subprocess.run([str(manager), '--sdk_root='+str(sdk), '--licenses'], check=True)
    subprocess.run([str(manager), '--sdk_root='+str(sdk), 'platform-tools',
                    'build-tools;'+host_tools.BUILD_TOOLS], check=True)
    tools = {'adb': str(sdk/'platform-tools/adb'),
             'aapt': str(sdk/'build-tools'/host_tools.BUILD_TOOLS/'aapt'),
             'apksigner': str(sdk/'build-tools'/host_tools.BUILD_TOOLS/'apksigner')}
    validate(tools)
    save(tools)
    print('DEPLOY_TOOLS=PASS (saved for subsequent Python commands)')


if __name__ == '__main__':
    try:main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print('FAILED: '+str(error)+'; SDK tools require a working JDK (17 or newer).', file=sys.stderr)
        sys.exit(1)
