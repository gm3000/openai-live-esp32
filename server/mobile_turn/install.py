"""Run on the paired Mac mini, from its private mobile service directory."""
import os
from pathlib import Path
import plistlib
import subprocess
import time

import mobile_relay


def install():
    os.umask(0o077)
    base=Path.home()/'.local/share/stackchan-mobile'
    if Path.cwd()!=base or base.stat().st_mode & 0o077:
        raise RuntimeError('Use the private mobile directory')
    label='local.stackchan.mobile.turn'
    plist=Path.home()/'Library/LaunchAgents'/(label+'.plist')
    domain='gui/'+str(os.getuid())
    exe=base/'stackchan-turn'
    doc=dict(Label=label,ProgramArguments=[str(exe)],WorkingDirectory=str(base),
             RunAtLoad=True,KeepAlive=True,ThrottleInterval=10,
             StandardErrorPath=str(base/'turn-error.log'))
    if plist.exists():
        if plistlib.loads(plist.read_bytes())!=doc:
            raise RuntimeError('Unexpected existing service')
        subprocess.run(['launchctl','bootout',domain,str(plist)],check=False)
    (base/'stackchan-turn.new').replace(exe)
    plist.write_bytes(plistlib.dumps(doc))
    subprocess.run(['launchctl','bootstrap',domain,str(plist)],check=True)
    for _ in range(20):
        time.sleep(.5)
        try:
            mobile_relay.control(op='health')
            print('TURN ready')
            return
        except OSError:
            pass
    raise RuntimeError('TURN failed to start')


if __name__=='__main__':
    install()
