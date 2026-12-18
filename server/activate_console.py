"""Switch the existing Mac mini LaunchAgent between v0203 and v02031 when idle."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import plistlib
import socket
import subprocess
import time

ROOT = Path.home()/'.local/share/stackchan-host'
PLIST = Path.home()/'Library/LaunchAgents/local.stackchan.voice.plist'
DOMAIN = f'gui/{os.getuid()}'


def load(raw):
    tmp = PLIST.with_suffix('.plist.new')
    tmp.write_bytes(raw)
    tmp.replace(PLIST)
    subprocess.run(['launchctl','bootstrap',DOMAIN,str(PLIST)],check=True)


def activate(rollback):
    os.umask(0o077)
    before = PLIST.read_bytes()
    config = plistlib.loads(before)
    old, new = ROOT/'v0203', ROOT/'v02031'
    if rollback:
        old, new = new, old
    if config['WorkingDirectory'] == str(new):
        print('Already active',new)
        return
    if config['WorkingDirectory'] != str(old):
        raise RuntimeError('Unexpected installation')
    for k in ('WorkingDirectory','StandardOutPath','StandardErrorPath'):
        config[k] = config[k].replace(str(old),str(new))
    args = [arg.replace(str(old),str(new)) for arg in config['ProgramArguments'] if arg != '--console']
    config['ProgramArguments'] = [*args,'--console']
    (new/'previous.plist').write_bytes(before)
    last = next(json.loads(l) for l in reversed((old/'metrics.jsonl').read_text().splitlines())
                if '"sample"' in l)
    if not 0 <= time.time()-datetime.fromisoformat(last['time']).timestamp() < 23 or any(
            last[k] for k in ('busy','peer','tracking','actions')):
        raise RuntimeError('Need a fresh idle heartbeat')
    subprocess.run(['launchctl','bootout',DOMAIN,str(PLIST)],check=True)
    try:
        load(plistlib.dumps(config))
        for _ in range(25):
            time.sleep(.5)
            try:
                for port in (45151,47821):
                    with socket.create_connection(('192.168.0.120',port),timeout=.5):
                        pass
                print('Active',new)
                return
            except OSError:
                continue
        raise RuntimeError('No listener')
    except BaseException:
        subprocess.run(['launchctl','bootout',DOMAIN,str(PLIST)])
        load(before)
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--rollback',action='store_true')
    activate(parser.parse_args().rollback)
