"""Local numeric counters only. No images, dialogue, credentials or raw network IDs."""
from datetime import datetime
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import struct
import time
import tool_receipts

FIELDS = """uptime_ms attenuation channel node busy peer standby speaking tx rx drops
waits rebuffers dma_empty cpu0_pm cpu1_pm internal min_internal dma_block psram
tracking locked frames wire_bytes vision_ms encode_ms misses fallback load
pair_ms failures failure_stage failure_at_ms failed_attenuation failed_elapsed_ms pressure_events worst_rx_gap_ms wifi_losses wifi_reason""".split()
STAGES = ('setup', 'connect', 'challenge', 'verify', 'join', 'offer', 'answer')
FORMAT = struct.Struct('<' + 'I'*len(FIELDS))
NATURAL = FIELDS + 'actions mood planned displayed movements'.split()
NATURAL_FORMAT = struct.Struct('<' + 'I'*len(NATURAL))
FOLLOW = struct.Struct('<IIII')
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
    fields, layout = (NATURAL, NATURAL_FORMAT) if data[:4] in (b'T093',b'T204',b'T205') else (FIELDS, FORMAT)
    end = 4 + layout.size
    extra = tool_receipts.SIZE if data[:4] in (b'T204',b'T205') else 0
    follow = data[:4] == b'T205'
    used = end+extra+(FOLLOW.size if follow else 0)
    if len(data) != 960 or data[:4] not in (b'T084',b'T093',b'T204',b'T205') or any(data[used:]):
        return False
    if extra:
        try:
            receipts = tool_receipts.unpack(data[end:end+extra])
        except ValueError:
            return False
    values = dict(zip(fields, layout.unpack_from(data, 4)))
    if values['failure_stage'] >= len(STAGES) or values['attenuation'] > 127:
        return False
    values['rssi'] = -values.pop('attenuation')
    values['failure_rssi'] = -values.pop('failed_attenuation')
    values['failure_stage'] = STAGES[values['failure_stage']] if values['failures'] else None
    if follow:
        attempts,steps,result,at = FOLLOW.unpack_from(data,end+extra)
        if result > 6:
            return False
        values.update(follow_attempts=attempts, follow_steps=steps, follow_result=result,
                      follow_age_ms=((values['uptime_ms']-at)&0xffffffff) if attempts else None)
    if fields is NATURAL:
        if values['actions']>1 or values['mood']>=11:
            return False
        if context is not None:
            context.device(values)
    # Keep receipt tags out of the rotating metrics log and dashboard stats.
    if extra:
        tool_receipts.history.device(receipts,time.monotonic())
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
