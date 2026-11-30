"""Resolve the newest official stable Aurora APK; verify compatibility and publisher, not a fixed version."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import urllib.request

API='https://gitlab.com/api/v4/projects/6922885/releases/permalink/latest'
SIGNER='4c626157ad02bda3401a7263555f68a79663fc3e13a4d4369a12570941aa280f'
PACKAGE='com.aurora.store'


def signer_tool(value=None):
    if value:
        found=shutil.which(str(value))
        if found:return str(Path(found).resolve())
        raise ValueError('apksigner not found: '+str(value))
    found=shutil.which('apksigner')
    if found:return found
    for name in ('ANDROID_HOME','ANDROID_SDK_ROOT'):
        if os.environ.get(name):
            candidate=Path(os.environ[name])/'build-tools/35.0.0/apksigner'
            if candidate.is_file():return str(candidate.resolve())
    raise ValueError('apksigner is required for Aurora publisher verification; supply --apksigner PATH')


def release_asset(release):
    tag=release.get('tag_name','')
    if release.get('upcoming_release') or not re.fullmatch(r'\d+(?:\.\d+){1,3}',tag):
        raise ValueError('Official latest Aurora release is not a stable numeric version')
    name='AuroraStore-'+tag+'.apk'
    # GitLab release Markdown uses project-relative uploads. Its project-scoped API is stable.
    match=re.search(r'\['+re.escape(name)+r'\]\((/uploads/[0-9a-f]+/'+re.escape(name)+r')\)',release.get('description',''))
    if not match:raise ValueError('Official Aurora release has no standard APK attachment')
    return tag,'https://gitlab.com/api/v4/projects/6922885'+match[1]


def prepare(cache,aapt,apksigner):
    with urllib.request.urlopen(API,timeout=30) as response:
        release=json.loads(response.read(2*1024*1024))
    version,url=release_asset(release)
    folder=Path(cache);folder.mkdir(parents=True,exist_ok=True)
    apk=folder/('AuroraStore-'+version+'.apk')
    if not apk.exists():
        temp=apk.with_suffix('.download')
        try:
            with urllib.request.urlopen(url,timeout=60) as response:
                payload=response.read(64*1024*1024+1)
            if len(payload)>64*1024*1024:raise ValueError('Aurora download exceeds size limit')
            temp.write_bytes(payload);os.replace(temp,apk)
        finally:temp.unlink(missing_ok=True)
    signer=signer_tool(apksigner)
    verified=subprocess.check_output([signer,'verify','--min-sdk-version','25','--print-certs',str(apk)],text=True)
    certs={value.lower() for value in re.findall(r'Signer #\d+ certificate SHA-256 digest: ([a-fA-F0-9]+)',verified)}
    if certs!={SIGNER}:raise ValueError('Aurora APK publisher signature differs from the expected official signer')
    badging=subprocess.check_output([aapt,'dump','badging',str(apk)],text=True)
    if not re.search(r"^package: name='com\.aurora\.store' ",badging,re.M):raise ValueError('Aurora APK package mismatch')
    sdk=re.search(r"^sdkVersion:'(\d+)'",badging,re.M)
    if not sdk or int(sdk[1])>25:raise ValueError('Latest Aurora APK does not support Android 7.1/API 25')
    actual=re.search(r"versionName='([^']+)'",badging)
    if not actual or actual[1]!=version:raise ValueError('Aurora release/APK version mismatch')
    return {'apk':str(apk.resolve()),'version':version,'url':url,'sha256':hashlib.sha256(apk.read_bytes()).hexdigest(),'signer':SIGNER}


def install(device,release):
    output=device.run('install','--no-streaming','-r',release['apk'],timeout=180)
    if 'Success' not in output:raise ValueError('Android did not confirm Aurora installation')
    state,_=device.package(PACKAGE)
    if not state['installed'] or state['hidden'] or state['enabled'] not in (0,1):raise ValueError('Aurora is not available after installation; Amazon Store will not be hidden')
    activities=device.shell('cmd','package','query-activities','--brief','--user','0','-a','android.intent.action.MAIN','-c','android.intent.category.LAUNCHER','-p',PACKAGE)
    if PACKAGE+'/' not in activities:raise ValueError('Aurora has no launchable activity; Amazon Store will not be hidden')
