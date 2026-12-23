"""Switch the existing Mac mini LaunchAgent between v100a1050 and v100a1200 when idle."""
import argparse
from datetime import datetime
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


def idle_heartbeat(directory):
    from metrics import recent
    samples = [r for r in recent(directory, 1) if r['event'] == 'sample']
    if not samples:
        return False
    last = samples[-1]
    age = time.time() - datetime.fromisoformat(last['time']).timestamp()
    return 0 <= age <= 20 and all(last.get(k) == 0 for k in ('busy','peer','actions','tracking'))


def activate(rollback, serial_idle=False, check_heartbeat=False):
    os.umask(0o077)
    before = PLIST.read_bytes()
    config = plistlib.loads(before)
    old, new = ROOT/'v100a1050', ROOT/'v100a1200'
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
    # Alpha 4 and 5 report idle state only over the board USB console.
    if check_heartbeat:
        if not idle_heartbeat(old):
            raise RuntimeError('No recent idle heartbeat. Service unchanged.')
    elif not serial_idle:
        raise RuntimeError('Use --idle-heartbeat or confirm idle via USB with --serial-idle')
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
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--serial-idle', action='store_true')
    group.add_argument('--idle-heartbeat', action='store_true')
    args = parser.parse_args()
    activate(args.rollback, args.serial_idle, args.idle_heartbeat)
