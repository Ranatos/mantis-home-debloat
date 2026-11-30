#!/usr/bin/env python3
"""Back up user APKs (including splits), or reinstall a verified backup. No app data or reset."""
import argparse
import host_tools
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

PACKAGE = re.compile(r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+\Z')


def run(command):
    result = subprocess.run([str(x) for x in command], capture_output=True, text=True, timeout=180)
    if result.returncode:raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return result.stdout.strip()


def write(path, data):
    temp=path.with_suffix('.tmp');temp.write_text(json.dumps(data,indent=2)+'\n');temp.chmod(0o600);temp.replace(path)


def certificates(signer, apk):
    out=run([signer,'verify','--min-sdk-version','25','--print-certs',apk])
    values=sorted(set(re.findall(r'Signer #\d+ certificate SHA-256 digest: ([0-9a-fA-F]+)',out)))
    if not values:raise RuntimeError('APK signer fingerprint unavailable')
    return values


def backup(args):
    if not args.output or not args.aapt or not args.apksigner:raise ValueError('backup requires --output, --aapt and --apksigner')
    base=Path(args.output).expanduser().resolve();base.mkdir(parents=True,exist_ok=True)
    root=base/('user-apps-'+time.strftime('%Y%m%dT%H%M%S'));root.mkdir(mode=0o700)
    adb=[args.adb,'-s',args.serial]
    data={'schema':1,'kind':'user-apks','status':'incomplete','device':run(adb+['shell','getprop','ro.serialno']),
          'fingerprint':run(adb+['shell','getprop','ro.build.fingerprint']), 'app_data_included':False,'apps':[],'errors':[]}
    listing=run(adb+['shell','pm','list','packages','-3','-i'])
    rows=re.findall(r'^package:(\S+)\s+installer=(\S+)',listing,re.M)
    if not rows:raise ValueError('No user applications returned; backup was not completed')
    write(root/'manifest.json',data)
    for package,installer in rows:
        try:
            if not PACKAGE.fullmatch(package):raise ValueError('Invalid package name')
            folder=root/package;folder.mkdir(mode=0o700)
            paths=[line[len('package:'):] for line in run(adb+['shell','pm','path','--user','0',package]).splitlines() if line.startswith('package:')]
            if not paths:raise ValueError('No APK paths returned')
            files=[];signers=None;version={}
            for index,remote in enumerate(paths):
                apk=folder/(str(index).zfill(3)+'-'+Path(remote).name)
                run(adb+['pull',remote,str(apk)]);apk.chmod(0o600)
                current=certificates(args.apksigner,apk)
                if signers is not None and current!=signers:raise ValueError('Split APK signatures differ')
                signers=current
                badging=run([args.aapt,'dump','badging',apk])
                if not re.search(r"^package: name='"+re.escape(package)+r"'",badging,re.M):raise ValueError('APK package mismatch')
                if Path(remote).name=='base.apk':
                    version={key:re.search(key+r"='([^']*)'",badging).group(1) for key in ('versionCode','versionName')}
                files.append({'path':str(apk.relative_to(root)),'sha256':hashlib.sha256(apk.read_bytes()).hexdigest(),'bytes':apk.stat().st_size})
            data['apps'].append({'package':package,'installer':installer,'signers_sha256':signers,**version,'apks':files,
                                  'play_signature_match':'not_checked'})
            print('BACKED_UP='+package+' apks='+str(len(files)),flush=True)
        except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
            data['errors'].append({'package':package,'error':str(error)});print('BACKUP_ERROR='+package+': '+str(error),file=sys.stderr,flush=True)
        write(root/'manifest.json',data)
    data['status']='complete' if not data['errors'] else 'incomplete';write(root/'manifest.json',data)
    print('MANIFEST='+str(root/'manifest.json'),flush=True)
    return 0 if data['status']=='complete' else 1


def restore(args):
    if not args.manifest:raise ValueError('restore requires --manifest FILE')
    manifest=Path(args.manifest).resolve();root=manifest.parent;data=json.loads(manifest.read_text())
    if data.get('schema')!=1 or data.get('kind')!='user-apks' or data.get('status')!='complete':raise ValueError('Backup is incomplete or unsupported')
    if not data.get('apps'):raise ValueError('Empty backup')
    # Verify every file before the first install. Never resign, uninstall or spoof installer identity.
    prepared=[]
    for app in data['apps']:
        if not PACKAGE.fullmatch(app['package']):raise ValueError('Invalid package in backup')
        files=[]
        for entry in app['apks']:
            path=(root/entry['path']).resolve()
            if root not in path.parents or hashlib.sha256(path.read_bytes()).hexdigest()!=entry['sha256']:raise ValueError('APK path/checksum mismatch')
            files.append(str(path))
        if not files:raise ValueError('Missing APK files')
        prepared.append((app['package'],files))
    for package,files in prepared:
        print(('INSTALL=' if args.apply else 'PLAN=')+package+' apks='+str(len(files)),flush=True)
        if args.apply:
            command=[args.adb,'-s',args.serial,'install' if len(files)==1 else 'install-multiple','-r',*files]
            result=run(command)
            if 'Success' not in result:raise RuntimeError('Android did not confirm successful installation')
    print('RESTORE=PASS' if args.apply else 'PLAN ONLY; add --apply. App data and logins are not restored.')
    return 0


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--adb',default=host_tools.adb_default());p.add_argument('--serial',required=True)
    sub=p.add_subparsers(dest='command',required=True)
    b=sub.add_parser('backup');b.add_argument('--output',default=str(host_tools.ROOT/'private-backups'));b.add_argument('--aapt');b.add_argument('--apksigner')
    r=sub.add_parser('restore');r.add_argument('--manifest');r.add_argument('--apply',action='store_true')
    args=p.parse_args()
    try:
        if args.command=='backup':
            args.aapt=host_tools.find('aapt',args.aapt)
            args.apksigner=host_tools.find('apksigner',args.apksigner)
            return backup(args)
        return restore(args)
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        print('FAILED: '+str(error),file=sys.stderr);return 1


if __name__=='__main__':sys.exit(main())
