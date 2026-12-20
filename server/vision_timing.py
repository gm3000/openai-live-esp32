"""Summarize continuous T207 tracking spans from numeric metrics, by call state."""
from collections import Counter
import json
import sys


def spans(lines):
    before = None
    totals = Counter()
    for line in lines:
        r = json.loads(line)
        if r.get('event') != 'sample' or 'image_tx_frames' not in r:
            continue
        if before and (not r['tracking'] or r['peer'] != before['peer'] or
                       r['uptime_ms'] <= before['uptime_ms'] or
                       r['image_tx_frames'] < before['image_tx_frames']):
            yield before['peer'], totals
            totals = Counter()
            before = None
        if r['tracking']:
            if before:
                for key in r:
                    if key.startswith('image_') or key in ('uptime_ms','misses','vision_slow',
                            'vision_expired','vision_late','vision_rejected','drops','rebuffers'):
                        totals[key] += r[key]-before[key]
            before = r
    if before:
        yield before['peer'], totals


def summary(peer, d):
    n, replies = d['image_tx_frames'], d['image_replies']
    duration = d['uptime_ms']/1000
    if not n or not duration:
        return
    row = dict(mode='Live' if peer else 'local', seconds=round(duration,2),
               frames=n, replies=replies, fps=round(n/duration,2),
               jpeg_bytes=round(d['image_jpeg_bytes']/n),
               records_per_frame=round(d['image_packets']/n,2))
    for name in ('capture','encode','seal','tcp','send','wait','open'):
        count = replies if name in ('wait','open') else n
        row[name+'_ms'] = round(d['image_'+name+'_us']/count/1000,3) if count else None
    row['other_send_ms'] = round((d['image_send_us']-d['image_seal_us']-d['image_tcp_us'])/n/1000,3)
    row['seal_pct_elapsed'] = round(d['image_seal_us']/duration/10000,2)
    for key in ('misses','vision_slow','vision_expired','vision_late','vision_rejected','drops','rebuffers'):
        row[key]=d[key]
    return row


if __name__ == '__main__':
    for peer, totals in spans(sys.stdin):
        result = summary(peer, totals)
        if result:
            print(json.dumps(result))
