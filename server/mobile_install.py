"""Install only the independent home HTTPS server in the logged-in user's domain."""
from pathlib import Path
import os
import plistlib
import secrets
import socket
import ssl
import subprocess
import sys
import time

import mobile_server as m

def install():
    os.umask(0o077)
    cert=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    cert.load_cert_chain(m.ROOT/'leaf.pem',m.ROOT/'leaf.key')
    assert (m.WEB/'index.html').is_file()
    pin=m.ROOT/'pair.txt'
    if not pin.exists():
        pin.write_text(''.join(secrets.choice("0123456789") for _ in range(8))+'\n')
    label='local.stackchan.mobile'
    path=Path.home()/'Library/LaunchAgents'/(label+'.plist')
    domain='gui/'+str(os.getuid())
    doc=dict(Label=label,ProgramArguments=[sys.executable,'-u',str(m.ROOT/'mobile_server.py')],
             WorkingDirectory=str(m.ROOT),RunAtLoad=True,KeepAlive=True,ThrottleInterval=10,
             StandardErrorPath=str(m.ROOT/'error.log'),StandardOutPath=str(m.ROOT/'service.log'))
    if path.exists():
        if plistlib.loads(path.read_bytes()).get('WorkingDirectory')!=str(m.ROOT):
            raise RuntimeError('Unexpected service')
        subprocess.run(['launchctl','bootout',domain,str(path)],check=False)
    path.write_bytes(plistlib.dumps(doc))
    subprocess.run(['launchctl','bootstrap',domain,str(path)],check=True)
    for _ in range(16):
        time.sleep(.5)
        try:
            with socket.create_connection((m.ADDR,m.PORT),timeout=1):
                print('Mobile listening',m.ORIGIN)
                return
        except OSError:
            pass
    raise RuntimeError('No HTTPS listener')

if __name__=='__main__':
    install()
