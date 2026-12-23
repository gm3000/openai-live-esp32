"""Paid Live smoke test on Mac mini. Synthetic speech, simulated device only."""
from collections import deque
import ctypes
import json
import socket
import time
import argparse
import tempfile
from pathlib import Path

import broker
import host
import media


def agent_probe(direct=False):
    import home_tools
    import sideband
    with tempfile.TemporaryDirectory() as tmp:
        old = broker.PROFILE, home_tools.DB
        budget = sideband.Budget(contextual=True, clock=True, demand_only=True)
        try:
            broker.PROFILE = Path(tmp)/'fictional.json'
            broker.PROFILE.write_text(json.dumps(dict(name="测试云朵", household="虚构测试家庭")))
            broker.PROFILE.chmod(0o600)
            home_tools.DB = Path(tmp)/'fixture.sqlite3'
            home_tools.web_update(dict(kind='shopping',enabled=True))
            if direct:
                home_tools.web_update(dict(kind='todo',enabled=True))
                budget.direct_home = home_tools.DirectHome('fixture')
            probe(agent=budget)
            rows = home_tools.snapshot()['entries']
            if direct:
                if len(rows)!=2 or {r['kind'] for r in rows} != {'shopping','todo'}:
                    raise RuntimeError('Missing shopping or todo')
                print('Fixture shopping and todo confirmed without Sideband')
                return
            if len(rows)!=1 or rows[0]['kind']!='shopping' or '苹果' not in rows[0]['text']:
                raise RuntimeError('Missing synthetic shopping receipt')
            print('Fixture shopping entry verified')
        finally:
            budget.discard()
            broker.PROFILE, home_tools.DB = old


def probe(motion=False, agent=None, volume=False, behavior=False, manual=None, natural=False, listening=False, semantic=False):
    motion = motion or behavior
    direct = agent and agent.direct_home
    audio = media.synth('你好，只回答好。')
    commands = ('请打开动作。', '请开心地点一下头。', '请关闭动作。') if motion else (
        '请打开眼神追踪。', '请关闭眼神追踪。')
    if agent:
        commands = ('请把苹果加入购物清单。', '请添加一条待办，明天浇花。' if direct else '请开始一个三十秒的倒计时。')
    if volume:
        commands = ('请把扬声器音量调到百分之六十。', '请把音量调大一点。', '音量调小十格。', '现在的音量是多少？')
        level = 76
    if behavior:
        commands = ('请打开动作。','请做一组兴奋庆祝动作，先惊讶再开心，抬头左右轻摆。','请关闭动作。')
    if manual:
        commands = ('请做一个先惊讶再开心的庆祝动作，不要打开动作开关。','请回正。','请做一组兴奋庆祝动作，先惊讶再开心，抬头左右轻摆。')
    if natural:
        commands = ('请做一个开心的招呼动作，不要打开动作开关。','请做一次左侧环弧动作。','我今天终于拿到了期待很久的录用通知，太开心了！')
    if listening:
        commands = ('我想跟你讲一件今天发生的事情，你先听我慢慢说。',)
    if semantic:
        commands = ('请听我讲完再回答，昨天我出门的时候发现钱包不见了，里面有我所有的证件和刚取出来的几千块钱，我吓坏了，沿着整条路来来回回找了好多遍，连公交车站和路边的座椅下面都找了，心里特别难过，觉得再也找不回来了，结果就在我快绝望的时候，突然接到了一个好消息，原来一位好心的同学捡到了钱包还专门骑车送到我家门口，里面的钱和证件一点儿都没有少，我好开心啊，特别感激那位同学，一直笑到现在，我的故事讲完了，你觉得我应该怎么感谢他呢？',)
    for command in commands:
        audio.extend([bytes(960)] * (220 if semantic else 635 if manual else 550 if agent else 395))
        audio.extend(media.synth(command))
    end_audio = 2.8 + len(audio)*.02
    mid_speech = []
    mid_faces = []
    start = None
    events = deque()
    calls = []
    pending = []
    receipt_at = None
    origin = time.monotonic()

    @host.SINK
    def receive(kind, data, size):
        if semantic and kind == 0 and start and 14 < time.monotonic()-start < end_audio-1:
            import array
            if max(map(abs,array.array('h',ctypes.string_at(data,size))), default=0)>1200:
                mid_speech.append(time.monotonic()-start)
        if kind == 1:
            event = json.loads(ctypes.string_at(data, size))
            if event['type'] in ('session.input_transcript.delta', 'session.output_transcript.delta'):
                if manual:
                    print(round(time.monotonic()-origin,3),event['type'],event.get('start_ms'),
                          event.get('end_ms'),len(event.get('delta','').strip()),flush=True)
                else:
                    print(event.get('delta', ''), end='', flush=True)
            if manual and event['type']=='session.delegation.created':
                print(round(time.monotonic()-origin,3),'delegation',flush=True)
            if event['type'] == 'response.event':
                events.append((event['event'],event.get('delegation_id')))

    lib = host.native()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(('api.openai.com', 443))
            doc = json.loads(host.offer(lib, receive, sock.getsockname()[0]))
        doc['session'] = broker.alpha_motion_session() if motion else broker.alpha_vision_session()
        if agent:
            doc['session'] = broker.alpha_agent_session(bool(direct))
        if volume:
            doc['session'] = broker.alpha_agent_session(volume=True)
        if behavior:
            doc['session'] = broker.alpha_agent_session(behavior=True)
        offer = broker.checked_offer(json.dumps(doc), True)
        if agent and '测试云朵' not in offer.decode():
            raise RuntimeError('Unexpected profile')
        answer = broker.answer_only(host.signal_offer(offer))
        host.check(lib.sc_answer(answer, len(answer)), 'answer')
        deadline = time.monotonic() + (100 if agent or manual else 65)
        start = None
        last_beat = -1
        closing = False
        n = 0
        while time.monotonic() < deadline:
            state = lib.sc_poll()
            now = time.monotonic()
            if state == host.ACTIVE and not closing:
                if start is None:
                    start = now
                    if agent and not direct:
                        agent.heartbeat(json.loads(answer)['session']['id'],
                                        dict(peer=1, tracking=0, actions=0))
                if manual and int(now-start) != last_beat:
                    last_beat = int(now-start)
                    manual.heartbeat(json.loads(answer)['session']['id'],
                                     dict(peer=1, tracking=0, displayed=int(last_beat>=14), actions=int(not semantic and (listening or last_beat>=26))))
                if now - start >= n * .02:
                    pcm = audio.popleft() if n >= 140 and audio else bytes(960)
                    host.check(lib.sc_mic(pcm, 960, n * 960), 'speech')
                    n += 1
            while events:
                sub, did = events.popleft()
                if sub['type'] == 'response.output_item.done':
                    item = sub['item']
                    if item['type'] == 'function_call':
                        name = item['name']
                        args = json.loads(item['arguments'])
                        if volume:
                            if name!='set_volume' or set(args)!={'op','value'}:
                                raise RuntimeError('Unexpected volume call')
                            op, value = args['op'],args['value']
                            if type(value)!=int or not 0<=value<=100 or op not in ('get','set','up','down'):
                                raise RuntimeError('Invalid volume arguments')
                            step = value or 5
                            target = {'get':level,'set':value,'up':min(100,level+step),'down':max(0,level-step)}[op]
                            result = json.dumps(dict(volume=target,changed=target!=level))
                            level = target
                            calls.append((op,level))
                        elif agent and name == 'host_home':
                            calls.append(name)
                            if not direct:
                                continue
                            packet = (b'H763'+item['call_id'].encode().ljust(65,b'\0')+
                                      did.encode().ljust(129,b'\0')+item['arguments'].encode())
                            reply = direct.reply(packet.ljust(960,b'\0'))
                            if not reply[4]:
                                raise RuntimeError('Direct tool rejected')
                            result = reply[5:].rstrip(b'\0').decode()
                        elif agent and name == 'countdown':
                            calls.append((args.get('op'), args.get('seconds')))
                            result = 'ok=1 timer=running remaining_seconds=30. Do not retry.'
                        elif manual and name == 'center_head' and args=={} and last_beat>=26:
                            calls.append('center_head')
                            result = '{"yaw_degrees":0,"pitch_degrees":15}'
                        elif name == 'set_expression' and motion:
                            calls.append((args.get('emotion'), args.get('gesture')))
                            result = 'Expression accepted. Gesture sequence completed, torque released.'
                            if semantic:
                                if args.get('gesture')!='none':
                                    raise RuntimeError('Unexpected gesture with actions off')
                                if 14 < now-start < end_audio-1:
                                    mid_faces.append(args.get('emotion'))
                                result='Expression accepted. No gesture requested.'
                            elif listening:
                                result = 'Silent face and conditional micro nod queued once. No spoken confirmation.'
                            elif manual and last_beat<26:
                                result = 'Expression accepted. Gesture skipped: actions_disabled.'
                        elif name == ('set_actions' if motion else 'set_tracking'):
                            if set(args) != {'enabled'} or type(args['enabled']) is not bool:
                                raise RuntimeError('Invalid switch arguments')
                            enabled = args['enabled']
                            calls.append(enabled)
                            if motion:
                                result = json.dumps(dict(actions_enabled=enabled, tracking_enabled=False))
                            else:
                                result = ('Tracking requested. Wait for a local frame before describing.'
                                          if enabled else 'Tracking disabled.')
                        else:
                            raise RuntimeError('Unexpected tool: ' + name)
                        print(name, calls[-1], flush=True)
                        pending.append(dict(type='function_call_output',
                                            call_id=item['call_id'], output=result))
                if manual and sub['type'] in ('response.created','response.failed','response.cancelled','response.incomplete'):
                    print(round(now-origin,3),sub['type'],flush=True)
                if sub['type'] == 'response.completed' and pending:
                    delay = 0
                    if manual:
                        delay = .02 if semantic or listening else .53 if calls[-1]=='center_head' else 2.4 if last_beat>=26 else .02
                        print(round(now-origin,3),'mock seconds',delay,flush=True)
                    receipt_at = now+delay
            if receipt_at is not None and now>=receipt_at:
                receipt_at = None
                for output in pending:
                    raw = json.dumps(output).encode()
                    host.check(lib.sc_result(raw, len(raw)), 'simulated receipt')
                pending.clear()
                host.check(lib.sc_continue(), 'continue')
            # Drain tool events before closing. A delayed delegation may finish
            # after the usual 46s audio window, especially on slow links.
            if start is not None and state == host.ACTIVE and not closing:
                elapsed = now - start
                finished = not pending and (calls.count('host_home')==2 if direct else (('start', 30) in calls and 'host_home' in calls))
                if agent and elapsed > 75 and not finished:
                    raise RuntimeError('Timed out waiting for agent tools')
                if elapsed > (34 if listening else 68 if manual else 50 if volume else 46 if motion or agent else 34) and not pending and (not agent or finished):
                    host.check(lib.sc_close(), 'close')
                    closing = True
            if state == host.CLOSED:
                break
            time.sleep(.002)
        if not closing or state != host.CLOSED:
            raise RuntimeError('Incomplete Live session')
        expected = [True, ('Happy', 'nod'), False] if motion else [True, False]
        if agent:
            expected = ['host_home']*2 if direct else ['host_home', ('start',30)]
        if volume:
            expected = [('set',60),('up',65),('down',55),('get',55)]
        if behavior:
            expected = [True, ('Surprise', 'cheer'), False]
        if manual:
            expected = [('Surprise','cheer'), 'center_head', ('Surprise','cheer')]
        if natural:
            if (pending or len(calls) != 3 or not all(isinstance(c, tuple) for c in calls)
                    or calls[1][1] != 'arc_l' or calls[2][0] not in ('Happy','Surprise')):
                raise RuntimeError(f'Unexpected reactions: {calls}')
            return
        if semantic:
            print('During story:',mid_faces,'speech frames above threshold:',len(mid_speech))
            if len(set(mid_faces))<2 or mid_speech:
                raise RuntimeError('Check semantic choices and silence')
            return
        if listening:
            if len(calls)!=1 or pending or not isinstance(calls[0],tuple) or calls[0][1]!='listen_nod':
                raise RuntimeError(f'Unexpected listening plan: {calls}')
            return
        if calls != expected or pending:
            raise RuntimeError(f'Unexpected switch calls: {calls}')
    finally:
        if manual:
            manual.discard()
        lib.sc_free()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--motion', action='store_true', help='Use Alpha 6 simulated action tools')
    parser.add_argument('--manual', action='store_true', help='Simulate the touchscreen action switch and paired heartbeat')
    parser.add_argument('--behavior', action='store_true', help='Test Alpha 8 via simulated gestures')
    parser.add_argument('--volume', action='store_true', help='Simulate the Live speaker using an empty household profile')
    parser.add_argument('--agent', action='store_true', help='Isolated Alpha 7 shopping + timer smoke test')
    parser.add_argument('--direct-home', action='store_true', help='Test local shopping and todo without Sideband')
    parser.add_argument('--natural', action='store_true', help='Simulate Alpha 9 left arc and personal news')
    parser.add_argument('--listening', action='store_true', help='Check silent preselection via simulated actions-on heartbeat')
    parser.add_argument('--semantic', action='store_true', help='Simulate a displayed listening cue and synthetic monologue')
    args = parser.parse_args()
    if args.manual or args.natural or args.listening or args.semantic:
        import sideband
        import home_tools
        with tempfile.TemporaryDirectory() as tmp:
            broker.PROFILE = Path(tmp)/'empty.json'
            home_tools.DB = Path(tmp)/'fixture.sqlite3'
            budget = sideband.Budget(contextual=True, clock=True, demand_only=True)
            budget.alpha_vision = budget.alpha_view = budget.alpha_behavior = True
            if args.semantic:
                from semantic_listener import Listener
                budget.listener = Listener()
            probe(behavior=True, manual=budget, natural=args.natural, listening=args.listening, semantic=args.semantic)
    elif args.volume or args.behavior:
        with tempfile.TemporaryDirectory() as tmp:
            broker.PROFILE = Path(tmp)/'empty.json'
            probe(volume=args.volume, behavior=args.behavior)
    elif args.agent or args.direct_home:
        agent_probe(args.direct_home)
    else:
        probe(args.motion)
