"""Generate a Wi-Fi and pairing header without loading OpenAI credentials."""
import ipaddress
import json
import os
from pathlib import Path
import secrets
from prepare_voice import load_wifi

os.umask(0o077)
root = Path(os.environ['LIVE_VOICE_PRIVATE_DIR'])
root.mkdir(mode=0o700, parents=True, exist_ok=True)
path = Path.home()/'.config/openai-live-esp32/wifi.json'
wifi = load_wifi(path)
ip = json.loads(path.read_text())['ipv4']
host = ipaddress.IPv4Address(os.environ['STACKCHAN_HOST'])
network = ipaddress.IPv4Network((ip['ip'], ip['mask']), strict=False)
if len(wifi) != 1 or host not in network or str(host) == ip['ip']:
    raise ValueError('Expected one static LAN profile and a distinct host')
keyfile = root/'pair.key'
if not keyfile.exists():
    with keyfile.open('xb') as f:
        f.write(secrets.token_bytes(32))
if keyfile.is_symlink() or keyfile.stat().st_mode & 0o077 or keyfile.stat().st_size != 32:
    raise ValueError('Invalid pairing file')
with (root/'live_voice_secrets.h').open('w') as f:
    print('#pragma once', file=f)
    print('struct LiveWifiProfile { const char *ssid; const char *password; };',file=f)
    print('static constexpr LiveWifiProfile LIVE_WIFI_PROFILES[] = {{'+
          json.dumps(wifi[0]['ssid'])+', '+json.dumps(wifi[0]['password'])+'}};',file=f)
    print('static constexpr unsigned LIVE_WIFI_PROFILE_COUNT = 1;', file=f)
    for name, field in zip(('IPV4','MASK','GATEWAY','DNS'),('ip','mask','gateway','dns')):
        print(f'#define LIVE_STATIC_{name} "{ipaddress.IPv4Address(ip[field])}"', file=f)
    print(f'#define TERMINAL_HOST "{host}"', file=f)
    print('static constexpr unsigned char PAIR_KEY[32] = {'+
          ','.join(map(str,keyfile.read_bytes()))+'};',file=f)
