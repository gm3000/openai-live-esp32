"""Explicit synthetic Live probe. No microphone, speaker, camera or physical tools."""
import array
import ctypes as C
import json
import socket
import time
from collections import deque

import host
import media
import robot
from hybrid_check import via_pairing
from sideband import Observer, Budget


def probe(template=None, sequence=False, spatial=False, view=False):
    if view and (not template or sequence or spatial):
        raise ValueError('View probe needs only the firmware offer')
    if view:
        next_view, consent, sent_image = 0, False, False
        image = bytes(255*(x//40%2) for x in range(320))*240
    if spatial and (sequence or not template):
        raise ValueError('Spatial probe needs only the firmware offer')
    if spatial:
        import vision
        # Synthetic label, not an accuracy test of Apple Vision.
        vision.detect_object = lambda _: ('杯子', True)
        image = bytes(19200)
        next_view, reply_text = 0, ''
    if sequence and not template:
        raise ValueError('Sequence probe requires a firmware offer')
    speech = media.synth('请安静听我讲完不要插话，我今天特别开心，因为我和几个好朋友一起准备了三个月的比赛，我们每天早上六点起床跑步训练，'
                         '然后一起去上班，下班又一起练习，一直到昨天终于参加比赛，而且我们最后真的拿到了第一名，'
                         '我到现在都特别激动，我想知道你觉得最值得高兴的是什么呢？')
    if template:
        speech = media.synth('请先调用表情工具，选一个好奇的倾听表情，在下一轮听我讲故事时安静展示，只回答准备好了。')
    if sequence:
        speech = media.synth('请调用表情工具预先安排下轮倾听。听我讲故事时，先好奇地看左上方，再开心地看着我。持续六秒，不动头。只回答准备好了。')
    if spatial:
        speech = media.synth('请只根据最近的镜头提示回答，不要拍照。人脸在你自己的哪一侧？画面里可能有什么物品？只说方向和物品。')
    if view:
        speech = media.synth('请开启看物模式。')
    while speech and max(array.array('h', speech[-1])) < 150:
        speech.pop()
    if not speech:
        raise RuntimeError('Empty speech')
    lib = host.native()
    events = deque()

    @host.SINK
    def sink(kind, data, size):
        if kind == 1:
            events.append(json.loads(C.string_at(data, size)))
        elif kind != 2 and max(array.array('h', C.string_at(data, size)), default=0)>700:
            events.append({'type':'voice'})

    tools = [robot.EXPRESSION,dict(host.TOOLS[0],name='get_head_pose')]
    observer = None
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as route:
            route.connect(('api.openai.com',443))
            ip = route.getsockname()[0].encode()
        body = C.create_string_buffer(16385)
        host.check(lib.sc_open(sink,ip,b'Speak Mandarin. While listening to a long story, silently delegate '
            b'one subtle set_expression with gesture none before the user finishes. Never interrupt.',
            json.dumps(tools).encode(),body,len(body)),'offer')
        doc = json.loads(body.value)
        if template:
            doc['session'] = template['session']
        answer = via_pairing(json.dumps(doc).encode(),True)
        host.check(lib.sc_answer(answer,len(answer)),'answer')
        start = time.monotonic()
        began = None
        sent = inputs = 0
        mock = host.Tools(None)
        prepared = False
        story = media.synth('我今天想和你分享一件开心的事情，我和朋友每天早上六点起床跑步，练了三个月，我们昨天终于拿到了第一名。') if template else None
        started = False
        seen = set()
        closing = False
        while time.monotonic()-start < 53:
            state = lib.sc_poll()
            if state < 0:
                raise RuntimeError('Peer failure')
            if state == host.ACTIVE and began is None:
                began = time.monotonic()
                observer = Observer(json.loads(answer)['session']['id'],Budget(True,True,contextual=spatial or view))
                end = 2+len(speech)*.02
                print('synthetic speech interval',2,end,flush=True)
            elapsed = time.monotonic()-(began or start)
            if spatial and began and not closing and elapsed >= next_view:
                now = time.monotonic()
                observer.observe(1,now,(0,0),120,geometry=(36,0))
                observer.view(now,1,67,120,(36,0),image)
                next_view = elapsed + .2
            if view and consent and not closing and elapsed >= next_view:
                now = time.monotonic()
                observer.context.device(dict(actions=0,tracking=1,mood=0,speaking=0))
                observer.observe(0,now)
                observer.view(now,0,0,0,None,image,shared=True)
                next_view = elapsed + .2
            while events:
                event = events.popleft()
                name = event['type']
                if not closing and name in ('session.delegation.created','response.event'):
                    results = mock.receive(event)
                    for item in results:
                        reply = json.loads(item)
                        if view and consent:
                            reply['output'] = 'VIEW enabled (synthetic test). No further tools.'
                        if prepared:
                            reply['output'] = 'Silent face queued. No movement or spoken confirmation.'
                        data = json.dumps(reply).encode()
                        host.check(lib.sc_result(data,len(data)),'mock tool')
                    if results:
                        host.check(lib.sc_continue(),'continue')
                if spatial and name == 'session.output_transcript.delta':
                    reply_text += event.get('delta','')
                if name == 'session.input_transcript.delta':
                    inputs += 1
                    if view:
                        print('synthetic input', event.get('delta','')[:35])
                    if not template and elapsed>6 and 'cue' not in seen and speech:
                        observer.signals.append((time.monotonic(),'nod'))
                        seen.add('cue')
                        print('cue',round(elapsed,2),flush=True)
                if name == 'response.event':
                    sub = event['event']
                    if view and sub['type']=='response.output_text.done' and observer.budget.limit.count:
                        sent_image = any(w in sub.get('text','') for w in ('条纹','竖','纵向'))
                        print('Synthetic stripes recognized',sent_image)
                    if sub['type']=='response.output_item.done'  and sub['item']['type']=='function_call':
                        name = sub['item']['name']
                        if view:
                            if name!='set_view' or consent or json.loads(sub['item']['arguments'])!={'enabled':True}:
                                raise RuntimeError('Unexpected tool in view test')
                            consent = True
                            print('Synthetic view request accepted')
                        if spatial:
                            raise RuntimeError('Unexpected tool during observation test')
                        if name=='set_expression':
                            args = json.loads(sub['item']['arguments'])
                            prepared = args.get('gesture') == 'listen_next'
                            if sequence:
                                expected = dict(emotion='Curious', gaze='up_left',
                                                then_emotion='Happy', then_gaze='focus',
                                                duration_ms=6000, carry_s=0)
                                misses = [k for k,v in expected.items() if args.get(k) != v]
                                print('sequence mismatches', misses, flush=True)
                                prepared &= not misses
                            print('queued by model',prepared,flush=True)
                if (started or spatial) and speech and name=='voice' and 'overlap' not in seen:
                    seen.add('overlap')
                    print('voice during input',round(elapsed,2))
                if name not in seen and name in ('session.input_transcript.delta','voice','set_expression',
                                                  'session.delegation.created','session.output_transcript.delta','error'):
                    print(name,round(elapsed,2),'during_input',bool(speech),flush=True)
                    seen.add(name)
            if state == host.ACTIVE and not closing and elapsed>=sent*.02:
                pcm = speech.popleft() if sent>=100 and speech else bytes(960)
                host.check(lib.sc_mic(pcm,960,sent*960),'synthetic mic')
                sent += 1
                if template and not view and not spatial and not started and elapsed>end+7:
                    if not prepared:
                        raise RuntimeError('No listening plan')
                    speech = story
                    end = elapsed+len(story)*.02
                    started = True
                    print('story interval',round(elapsed,2),round(end,2),flush=True)
                if (started or not template or spatial or view) and elapsed>end+(17 if view else 9 if spatial else 5):
                    host.check(lib.sc_close(),'close')
                    closing = True
            if state == host.CLOSED:
                if not inputs or not closing or 'overlap' in seen:
                    raise RuntimeError('Missing input, early close or voice during story')
                if not template and not observer.confirmed.is_set():
                    raise RuntimeError('Missing observation acknowledgement')
                if view and (not sent_image or observer.budget.limit.count!=1):
                    raise RuntimeError('Missing or repeated synthetic frame')
                if spatial:
                    result = dict(ack=observer.confirmed.is_set(), direction='右' in reply_text and '左' not in reply_text,
                                  object='杯' in reply_text)
                    print('Synthetic view',result)
                    if not all(result.values()):
                        raise RuntimeError('Incomplete synthetic view answer')
                print('closed inputs',inputs,'queued',prepared)
                return
            time.sleep(.001)
        raise RuntimeError('Timeout')
    finally:
        if observer:
            observer.close()
        lib.sc_free()


if __name__=='__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--offer', type=argparse.FileType('r'))
    parser.add_argument('--sequence', action='store_true')
    parser.add_argument('--spatial', action='store_true')
    parser.add_argument('--view', action='store_true')
    args = parser.parse_args()
    probe(json.load(args.offer) if args.offer else None, args.sequence, args.spatial, args.view)
