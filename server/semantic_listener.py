"""Ask the current Live backend for a silent reaction. No text buffer or timer."""
from collections import deque
import json
import secrets


class Listener:
    def __init__(self):
        self.sample = None
        self.recent = deque(maxlen=4)
        self.count = 0
        self.active = False
        self.previous = None
        self.last_send = -100
        self.last_input = None
        self.units = 0
        self.pending = False

    def heartbeat(self, now, values):
        # Publish a single immutable snapshot from the LAN thread.
        self.sample = (now, values.get('displayed'), bool(
            values.get('peer') and not values.get('standby') and
            not values.get('speaking') and not values.get('view') and
            not values.get('audio_trial')), values.get('actions') == 1)
        if self.previous is None:
            self.previous = values.get('displayed')

    def reset(self):
        self.active = self.pending = False
        self.last_input = None
        self.units = 0
        self.previous = self.sample[1] if self.sample else None

    def event(self, now, event, blocked=False):
        kind = event.get('type')
        if (not self.sample or now - self.sample[0] > 5 or not self.sample[2]
                or kind in ('error', 'session.paused', 'session.resumed', 'session.closed')
                or (kind == 'session.output_transcript.delta' and event.get('delta','').strip())):
            self.reset()
            return
        _, shown, _, actions = self.sample
        if kind == 'response.event':
            sub = event.get('event') or {}
            if sub.get('type') in ('response.cancelled','response.incomplete','response.failed'):
                self.reset()
            if sub.get('type') == 'response.output_item.done':
                item = sub.get('item') or {}
                if item.get('type') == 'function_call' and item.get('name') != 'set_expression':
                    self.reset()
            if sub.get('type') == 'response.completed':
                self.pending = False
            return
        if kind != 'session.input_transcript.delta':
            return
        delta = event.get('delta','').strip()
        if not delta:
            return
        if self.last_input is not None and now-self.last_input > 1.8:
            self.reset()
        if shown is not None and self.previous is not None and shown > self.previous:
            self.active = True
            self.units = 0
            self.started = now
        self.previous = shown
        self.last_input = now
        if not self.active:
            return
        self.units += len(delta)
        if (blocked or self.pending or self.units < 14 or now-self.started < 3.5 or
                now-self.last_send < 7 or self.count >= 20 or
                (len(self.recent) == 4 and now-self.recent[0] < 60)):
            return
        self.recent.append(now)
        self.count += 1
        self.units = 0
        self.last_send = now
        self.pending = True
        # Only constants leave the device service. Live already has the audio.
        motion = ('Only if appropriate and allowed, micro_nod once; otherwise none.'
                  if actions else 'Gesture none only.')
        note = ('[QUIET_FACE] Silently consider the emotional change in the latest part of '
                'the ongoing story. If meaningful, call only set_expression once now, '
                'duration_ms 3500. No change: no tool. No speech. ' + motion)
        key = secrets.token_hex(8)
        return (
            json.dumps(dict(type='response.item.create',event_id='listen_'+key,
                            item=dict(type='message',role='user',
                                      content=[dict(type='input_text',text=note)]))),
            json.dumps(dict(type='response.create',event_id='react_'+key)),
        )
