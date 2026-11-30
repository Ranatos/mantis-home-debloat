"""Resolve explicit, installed, or locally prepared Android host tools."""
import json
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'private-build/host-tools.json'
BUILD_TOOLS = '35.0.0'


def executable(path):
    return path.is_file() and os.access(path, os.X_OK)


def configured():
    if not CONFIG.exists():return {}
    value = json.loads(CONFIG.read_text())
    if not isinstance(value, dict):raise ValueError('Invalid host-tools configuration; rerun host setup')
    return value


def find(name, value=None):
    if value:
        found = shutil.which(str(value))
        if found:return str(Path(found).resolve())
        raise ValueError(name + ' unavailable: ' + str(value))
    found = shutil.which(name)
    if found:return str(Path(found).resolve())
    for key in ('ANDROID_HOME', 'ANDROID_SDK_ROOT', 'MANTIS_SDK_DIR'):
        if os.environ.get(key):
            relative = 'platform-tools/adb' if name == 'adb' else 'build-tools/'+BUILD_TOOLS+'/'+name
            candidate = Path(os.environ[key]) / relative
            if executable(candidate):return str(candidate.resolve())
    value = configured().get(name)
    if value and executable(Path(value)):return str(Path(value).resolve())
    for sdk in (Path.home()/'Library/Android/sdk', Path.home()/'Android/Sdk'):
        relative = 'platform-tools/adb' if name == 'adb' else 'build-tools/'+BUILD_TOOLS+'/'+name
        candidate = sdk/relative
        if executable(candidate):return str(candidate.resolve())
    raise ValueError(name + ' is required; run scripts/setup-macos-host.sh or supply its explicit path')


def adb_default():
    # Keep previews/help usable before setup; execution reports a missing adb normally.
    try:return find('adb')
    except ValueError:return 'adb'
