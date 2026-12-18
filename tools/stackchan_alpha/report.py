"""Check the actual images and linked libraries without touching a serial port."""
from hashlib import sha256
from pathlib import Path
import json
import os

root = Path(os.environ.get('STACKCHAN_ALPHA_HOME', Path.home()/'.local/share/stackchan-alpha'))
official = root/'official/firmware'
images = [('official', official, 'stack-chan'), ('probe', root/'probe', 'stackchan_link_probe'),
          ('combined', root/'combined', 'stack-chan')]
partition = (official/'partitions.csv').read_bytes()
for line in partition.decode().splitlines():
    fields = [field.strip() for field in line.split(',')]
    if fields[0] == 'ota_0':
        offset, capacity = (int(field, 0) for field in fields[3:5])
        break
else:
    raise RuntimeError('Missing ota_0')

for label, folder, name in images:
    if (folder/'partitions.csv').read_bytes() != partition:
        raise RuntimeError(f'{label}: unexpected partition layout')
    build = folder/'build'
    config = json.loads((build/'config/sdkconfig.json').read_text())
    if config['IDF_TARGET'] != 'esp32s3':
        raise RuntimeError('Unexpected chip')
    if label != 'official':
        symbols = {line.split()[-1] for line in (build/'alpha.symbols').read_text().splitlines()
                   if ' T ' in line}
        required = {'live_esp32_init', 'live_esp32_start', 'live_esp32_stop', 'live_esp32_status',
                    'peer_connection_create', 'dtls_srtp_init', 'mbedtls_ssl_handshake',
                    'srtp_protect', 'usrsctp_init_nothreads', 'esp_opus_dec_decode', 'esp_opus_enc_process'}
        if required - symbols:
            raise RuntimeError(f'{label}: missing {sorted(required - symbols)}')
        description = json.loads((build/'project_description.json').read_text())
        paths = dict(zip(description['build_components'], description['build_component_paths']))
        if Path(paths['mbedtls']).resolve() != (root/'peer/mbedtls').resolve():
            raise RuntimeError(f'{label}: wrong TLS component')
        if not all(config.get('MBEDTLS_' + key) for key in (
                'SSL_PROTO_DTLS', 'SSL_DTLS_SRTP', 'SSL_KEEP_PEER_CERTIFICATE', 'CERTIFICATE_BUNDLE')):
            raise RuntimeError(f'{label}: missing WebRTC requirements')
    data = (build/(name+'.bin')).read_bytes()
    if not data or data[0] != 0xe9 or len(data) > capacity:
        raise RuntimeError(f'{label}: invalid image or partition overflow')
    print(f'{label}: {len(data)} bytes, {capacity-len(data)} free at {offset:#x}, sha256 {sha256(data).hexdigest()}')
