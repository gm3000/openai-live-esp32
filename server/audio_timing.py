"""Aggregate T208–T211 by continuous Live span. Do not mix tracking states."""
import json
import sys

COUNTERS = ('tx', 'rx', 'rtp_sequence_gaps', 'rtp_reordered', 'rtp_late_dropped',
            'rtp_buffer_dropped', 'rtp_playout_gaps', 'rtp_stalls', 'rx_queue_drops',
            'control_cycle_over_20ms', 'rebuffers', 'waits', 'dma_empty', 'misses')


RECOVERY = ('udp_packets', 'udp_stalls', 'rtp_rejected', 'plc_frames', 'plc_errors',
            'interruption_cuts', 'cut_packets')
SUPPLY = ('rtp_expired_gaps', 'rtp_pressure_gaps', 'rtp_duplicates', 'udp_burst_packets',
          'supply_over_20ms', 'supply_over_60ms', 'supply_queued', 'decode_over_20ms',
          'write_over_30ms', 'short_primes', 'mic_samples', 'mic_near_full_scale_samples',
          'voiced_samples', 'decoded_near_full_scale_samples')
PHASES = ('normal', 'voice', 'wire', 'capture', 'encode', 'full')


def counters(row):
    return (COUNTERS + (RECOVERY if 'udp_packets' in row else ()) +
            (SUPPLY if 'supply_max_us' in row else ()))


def summarize(rows):
    if len(rows) < 2:
        return
    first, last = rows[0], rows[-1]
    seconds = (last['uptime_ms'] - first['uptime_ms']) / 1000
    delta = {key: last[key] - first[key] for key in counters(first)}
    if 'udp_packets' in first:
        delta.update(udp_call_max_gap_ms=last['udp_max_gap_ms'],
                     cycle_call_max_us=last['control_cycle_max_us'],
                     reorder_ms=sorted({r['reorder_wait_ms'] for r in rows}),
                     reserve_ms=sorted({r['playout_target_ms'] for r in rows}))
    if 'supply_max_us' in first:
        delta['phase'] = PHASES[first['audio_trial']]
        delta['trial_steps'] = last['trial_steps'] - first['trial_steps']
        for name in ('supply', 'decode', 'speaker_write', 'rx_queue_age'):
            delta[name+'_call_max_ms'] = last[name+'_max_us']/1000
        delta['latest_prime_ms'] = last['last_prime_ms']
        delta['voiced_estimate_s'] = round(delta['voiced_samples']/24000, 2)
        delta['mic_clip_pct'] = (round(100*delta['mic_near_full_scale_samples'] /
                                       delta['mic_samples'], 4) if delta['mic_samples'] else None)
        delta['playout_gaps_per_s'] = round(delta['rtp_playout_gaps']/seconds, 2)
    if 'view' in first:
        delta['view'] = first['view']
    return dict(tracking=first['tracking'], seconds=round(seconds, 2),
                rx_per_s=round(delta['rx']/seconds, 2),
                jitter_peak_sample_ms=max(r['rtp_jitter_us'] for r in rows)/1000,
                pressure_peak=max(r['vision_pressure'] for r in rows),
                call_max_gap_ms=last['worst_rx_gap_ms'], **delta)


def spans(lines):
    rows = []
    for line in lines:
        r = json.loads(line)
        if r.get('event') != 'sample':
            continue
        active = 'rtp_jitter_us' in r and r['peer']
        if rows and (not active or counters(r) != counters(rows[-1]) or
                     r.get('audio_trial') != rows[-1].get('audio_trial') or
                    r.get('view') != rows[-1].get('view') or
                     r.get('trial_steps', 0) < rows[-1].get('trial_steps', 0) or
                     r['tracking'] != rows[-1]['tracking'] or
                     r['uptime_ms'] <= rows[-1]['uptime_ms'] or
                     any(r[k] < rows[-1][k] for k in counters(r))):
            if len(rows) >= 2:
                yield summarize(rows)
            rows = []
        if active:
            rows.append(r)
    if len(rows) >= 2:
        yield summarize(rows)


if __name__ == '__main__':
    for row in spans(sys.stdin):
        print(json.dumps(row))
