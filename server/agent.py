"""Manage the paired terminal listener in the current macOS login session."""
import argparse
import os
from pathlib import Path
import plistlib
import subprocess
import time

ROOT = Path(__file__).resolve().parent
LABEL = 'local.stackchan.voice'
DOMAIN = f'gui/{os.getuid()}'
TARGET = f'{DOMAIN}/{LABEL}'
PLIST = Path.home()/'Library/LaunchAgents'/f'{LABEL}.plist'


def config():
    return dict(Label=LABEL, RunAtLoad=True, KeepAlive=True, ThrottleInterval=15,
                WorkingDirectory=str(ROOT), EnvironmentVariables={'PYTHONUTF8': '1'},
                ProgramArguments=[str(ROOT/'.venv/bin/python'), '-u', str(ROOT/'lan.py'),
                                  '--bind', '192.168.0.120', '--port', '45151',
                                  '--device', '192.168.0.231'] +
                                 {'v070': ['--perception'], 'v071': ['--social'], 'v072': ['--social'],
                                  'v073': ['--social'], 'v074': ['--gestures'], 'v0741': ['--gestures'],
                                  'v0742': ['--gestures'], 'v078': ['--multimodal'],
                                  'v0781': ['--multimodal'], 'v0782': ['--multimodal'],
                                  'v0783': ['--multimodal'], 'v084': ['--multimodal'], 'v093': ['--multimodal'],
                                  'v0120': ['--multimodal'], 'v0121': ['--multimodal'],
                                  'v0122': ['--multimodal'],
                                  'v0123': ['--multimodal'],
                                  'v0124': ['--multimodal'],
                                  'v0125': ['--multimodal'],
                                  'v0126': ['--multimodal'],
                                  'v0130': ['--multimodal'],
                                  'v0131': ['--multimodal'],
                                  'v0132': ['--multimodal'],
                                  'v0133': ['--multimodal'],
                                  'v0134': ['--multimodal'],
                                  'v0135': ['--multimodal'],
                                  'v0136': ['--multimodal'],
                                  'v0140': ['--multimodal'],
                                  'v0141': ['--multimodal']}.get(ROOT.name, []),
                StandardOutPath=str(ROOT/'listener.log'),
                StandardErrorPath=str(ROOT/'listener.log'), Umask=0o077)


def loaded():
    return subprocess.run(['launchctl', 'print', TARGET], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def main(action):
    os.umask(0o077)
    if action == 'status':
        print('loaded' if loaded() else 'not loaded')
        return
    if PLIST.is_symlink() or (PLIST.exists() and plistlib.loads(PLIST.read_bytes()) != config()):
        raise SystemExit('Unexpected existing LaunchAgent. Check configuration.')
    if loaded():
        if not PLIST.exists():
            raise SystemExit('Unexpected running job')
        subprocess.run(['launchctl', 'bootout', TARGET], check=True)
        for _ in range(50):
            if not loaded():
                break
            time.sleep(.1)
    if action == 'uninstall':
        PLIST.unlink(missing_ok=True)
        return
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    if not PLIST.exists():
        with PLIST.open('xb') as out:
            plistlib.dump(config(), out)
    subprocess.run(['plutil', '-lint', str(PLIST)], check=True)
    subprocess.run(['launchctl', 'bootstrap', DOMAIN, str(PLIST)], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['install', 'status', 'uninstall'])
    main(parser.parse_args().action)
