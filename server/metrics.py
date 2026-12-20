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
VISION_FIELDS = ('capture_ms', 'jpeg_ms', 'vision_send_ms', 'vision_wait_ms',
                 'vision_slow', 'vision_expired', 'vision_late', 'vision_rejected',
                 'vision_partial_reads', 'vision_reconnect_reason')
VISION = struct.Struct('<10I')
IMAGE_FIELDS = ('image_tx_frames', 'image_jpeg_bytes', 'image_packets',
                'image_capture_us', 'image_encode_us', 'image_seal_us',
                'image_tcp_us', 'image_send_us', 'image_replies',
                'image_wait_us', 'image_open_us')
IMAGE = struct.Struct('<11Q')
AUDIO_FIELDS = ('rtp_sequence_gaps', 'rtp_reordered', 'rtp_late_dropped', 'rtp_buffer_dropped',
                'rtp_playout_gaps', 'rtp_jitter_us', 'rtp_stalls', 'control_cycle_over_20ms',
                'rx_queue_drops', 'vision_pressure')
AUDIO = struct.Struct('<10I')
RECOVERY_FIELDS = ('udp_packets', 'udp_max_gap_ms', 'udp_stalls', 'rtp_rejected',
                   'reorder_wait_ms', 'playout_target_ms', 'plc_frames', 'plc_errors',
                   'interruption_cuts', 'cut_packets', 'control_cycle_max_us')
RECOVERY = struct.Struct('<11I')
SUPPLY_FIELDS = ('rtp_expired_gaps', 'rtp_pressure_gaps', 'rtp_duplicates', 'udp_burst_packets',
                 'supply_over_20ms', 'supply_over_60ms', 'supply_queued', 'supply_max_us',
                 'decode_over_20ms', 'write_over_30ms', 'last_prime_ms', 'short_primes',
                 'mic_samples', 'mic_near_full_scale_samples', 'voiced_samples',
                 'decode_max_us', 'speaker_write_max_us', 'rx_queue_age_max_us',
                 'decoded_near_full_scale_samples', 'audio_trial', 'trial_steps')
SUPPLY = struct.Struct('<21I')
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
    if len(data) != 960 or data[:4] not in (
            b'T084', b'T093', b'T204', b'T205', b'T206', b'T207', b'T208', b'T209', b'T210', b'T211'):
        return False
    version = int(data[1:4])
    fields, layout = (NATURAL, NATURAL_FORMAT) if version >= 93 else (FIELDS, FORMAT)
    end = 4 + layout.size
    extra = tool_receipts.SIZE if version >= 204 else 0
    follow = version >= 205
    used = end + extra + (FOLLOW.size if follow else 0)
    values = dict(zip(fields, layout.unpack_from(data, 4)))
    for since, names, fmt in ((206, VISION_FIELDS, VISION), (207, IMAGE_FIELDS, IMAGE),
                              (208, AUDIO_FIELDS, AUDIO), (209, RECOVERY_FIELDS, RECOVERY),
                              (210, SUPPLY_FIELDS, SUPPLY), (211, ('view',), struct.Struct('<I'))):
        if version >= since:
            values.update(zip(names, fmt.unpack_from(data, used)))
            used += fmt.size
    if any(data[used:]) or values.get('vision_reconnect_reason', 0) > 7:
        return False
    if version >= 211 and (values['view'] > 1 or (values['view'] and (
            (values['busy'], values['peer'], values['tracking']) != (1, 1, 1)
            or values['standby'] or values['audio_trial']))):
        return False
    if values.get('vision_pressure', 0) > 2 or values.get('reorder_wait_ms', 0) not in (0,40,80,120):
        return False
    if version >= 210 and (values['audio_trial'] > 5 or values['last_prime_ms'] > 420 or
                           values['supply_over_60ms'] > values['supply_over_20ms'] or
                           values['supply_queued'] > values['supply_over_20ms']):
        return False
    if extra:
        try:
            receipts = tool_receipts.unpack(data[end:end+extra])
        except ValueError:
            return False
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
