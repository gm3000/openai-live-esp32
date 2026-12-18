"""Local numeric counters only. No images, dialogue, credentials or raw network IDs."""
from datetime import datetime
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import struct

FIELDS = """uptime_ms attenuation channel node busy peer standby speaking tx rx drops
waits rebuffers dma_empty cpu0_pm cpu1_pm internal min_internal dma_block psram
tracking locked frames wire_bytes vision_ms encode_ms misses fallback load
pair_ms failures failure_stage failure_at_ms failed_attenuation failed_elapsed_ms pressure_events worst_rx_gap_ms wifi_losses wifi_reason""".split()
STAGES = ('setup', 'connect', 'challenge', 'verify', 'join', 'offer', 'answer')
FORMAT = struct.Struct('<' + 'I'*len(FIELDS))
NATURAL = FIELDS + 'actions mood planned displayed movements'.split()
NATURAL_FORMAT = struct.Struct('<' + 'I'*len(NATURAL))
LOG = logging.getLogger('stackchan.metrics')
LOG.propagate = False


on_sample = None


def configure(directory):
    os.umask(0o077)
    handler = RotatingFileHandler(Path(directory)/'metrics.jsonl', maxBytes=2**20, backupCount=3)
    LOG.addHandler(handler)
    LOG.setLevel(logging.INFO)


def record(**values):
    LOG.info(json.dumps(dict(time=datetime.now().astimezone().isoformat(timespec='milliseconds'),
                             **values), separators=(',', ':')))


def receive(data, context=None, *, heartbeat=None):
    fields, layout = (NATURAL, NATURAL_FORMAT) if data[:4] == b'T093' else (FIELDS, FORMAT)
    if len(data) != 960 or data[:4] not in (b'T084',b'T093') or any(data[4+layout.size:]):
        return False
    values = dict(zip(fields, layout.unpack_from(data, 4)))
    if values['failure_stage'] >= len(STAGES) or values['attenuation'] > 127:
        return False
    values['rssi'] = -values.pop('attenuation')
    values['failure_rssi'] = -values.pop('failed_attenuation')
    values['failure_stage'] = STAGES[values['failure_stage']] if values['failures'] else None
    if fields is NATURAL:
        if values['actions']>1 or values['mood']>=11:
            return False
        if context is not None:
            context.device(values)
    if heartbeat:
        heartbeat(values)
    if on_sample:
        on_sample(values)
    record(event='sample', **values)
    return True


def recent(directory, minutes):
    cutoff = datetime.now().timestamp()-minutes*60
    base = Path(directory)/'metrics.jsonl'
    previous = None
    for path in [Path(str(base)+'.'+str(i)) for i in (3,2,1)]+[base]:
        try:
            stream = path.open()
        except FileNotFoundError:
            continue
        with stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row['event'] == 'sample':
                    if previous:
                        seconds = (row['uptime_ms']-previous['uptime_ms'])/1000
                        if seconds > 0 and row['frames'] >= previous['frames']:
                            row['fps'] = round((row['frames']-previous['frames'])/seconds,2)
                            delta = (row['wire_bytes']-previous['wire_bytes']) % 2**32
                            row['vision_kbps'] = round(delta*.008/seconds,1)
                    previous = row
                if datetime.fromisoformat(row['time']).timestamp() >= cutoff:
                    yield row


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--minutes',type=int,default=10)
    args = parser.parse_args()
    for row in recent(Path(__file__).resolve().parent,args.minutes):
        print(json.dumps(row,separators=(',',':')))
