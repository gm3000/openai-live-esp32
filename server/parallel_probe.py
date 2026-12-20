"""One paid synthetic Live session. Passive Sideband, no hardware or household data."""
import collections
import ctypes as C
import hashlib
import json
import math
from pathlib import Path
import socket
import tempfile
import threading
from time import monotonic as clock, sleep

from websockets.sync.client import connect
import broker
import host
import media
import sideband


class Trace:
    def __init__(self):
        self.arrivals = collections.defaultdict(list)
        self.total = self.audio = self.messages = 0

    def record(self, event, at, size):
        self.total += size
        self.messages += 1
        kind = event.get('type', '')
        if 'audio.delta' in kind:
            self.audio += size
            return
        item = event.get('event') or {}
        payload = item.get('item') or {}
        if kind == 'response.event' and item.get('type') == 'response.output_item.done' and payload.get('type') == 'function_call':
            key = ('tool', payload.get('call_id'))
        elif kind == 'session.delegation.created':
            key = ('delegation', (event.get('delegation') or {}).get('id'))
        elif kind == 'response.event':
            key = (item.get('type'), item.get('response_id') or (item.get('response') or {}).get('id'))
        elif kind in ('session.input_transcript.delta','session.output_transcript.delta'):
            key = (kind, event.get('event_id'))
            # Unique chunks only for transports with different envelope IDs.
            delta = event.get('delta','')
            if delta.strip():
                self.arrivals['chunk',kind,hashlib.sha256(delta.encode()).digest()].append(at)
        else:
            return
        if key[1]:
            self.arrivals[key].append(at)


def summary(rtc, ws):
    for label in ('tool','delegation','response.created','response.completed',
                  'session.input_transcript.delta','session.output_transcript.delta','chunk'):
        def unique(trace):
            return {k:v[0] for k,v in trace.arrivals.items() if k[0]==label and len(v)==1}
        a,b = unique(rtc),unique(ws)
        pairs = sorted((a[k], b[k]) for k in a.keys() & b.keys())
        if a or b:
            delays = sorted(round(1000*(y-x)) for x,y in pairs)
            print(label, 'rtc',len(a),'ws',len(b),'matched',len(pairs),
                  'ms p50/p95/max', [delays[math.ceil(q*len(delays))-1] for q in (.5,.95,1)] if pairs else [])
            if label in ('tool','delegation'):
                print('arrival seconds RTC/WS',[(round(x,3),round(y,3)) for x,y in pairs])


def run():
    audio = collections.deque()
    for offset, phrase in [(5,'你好，只回答好。'),(14,'请把苹果加入购物清单。'),
                           (32,'请添加一条待办，明天浇花。'),(51,'请开始三十秒倒计时。'),
                           (68,'请从一数到十。')]:
        audio.extend([bytes(960)]*(50*offset-len(audio)))
        audio.extend(media.synth(phrase))
    rtc,ws = Trace(),Trace()
    stop = threading.Event()
    queue = collections.deque()
    lib = host.native()
    lib.sc_opus_bytes.restype = C.c_uint64
    began = None
    def listen(sid):
        for delay in (0,1,3,5):
            if stop.wait(delay):
                return
            try:
                with connect('wss://api.openai.com/v1/live/sessions/'+sid+'/attach',
                             additional_headers={'Authorization':'Bearer '+host.api_token()},
                             proxy=None,compression=None,logger=sideband.LOG,open_timeout=10,
                             close_timeout=1,max_queue=8,max_size=1048576) as sock:
                    print('attached',round(clock()-began,2))
                    while not stop.is_set():
                        try:
                            data = sock.recv(timeout=.2)
                        except TimeoutError:
                            continue
                        at = clock()-began
                        event = json.loads(data)
                        ws.record(event,at,len(data.encode()) if isinstance(data,str) else len(data))
                        if event.get('type')=='session.closed':
                            return
            except Exception as e:
                if not stop.is_set():
                    print('WS disconnect',round(clock()-began,2),type(e).__name__,
                          getattr(getattr(e,'sent',None),'code',None),getattr(getattr(e,'rcvd',None),'code',None))

    @host.SINK
    def receive(kind,data,n):
        if kind==1 and began is not None:
            at = clock()-began
            event = json.loads(C.string_at(data,n))
            rtc.record(event,at,n)
            if event.get('type')=='response.event':
                queue.append(event['event'])

    thread = None
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
            sock.connect(('api.openai.com',443))
            doc=json.loads(host.offer(lib,receive,sock.getsockname()[0]))
        doc['session']=broker.alpha_agent_session()
        with tempfile.TemporaryDirectory() as tmp:
            broker.PROFILE=Path(tmp)/'fictional.json'
            broker.PROFILE.write_text(json.dumps(dict(name='测试云朵',household='虚构测试家庭')))
            broker.PROFILE.chmod(0o600)
            body=broker.checked_offer(json.dumps(doc),True)
            assert '测试云朵' in body.decode()
            answer=broker.answer_only(host.signal_offer(body))
        host.check(lib.sc_answer(answer,len(answer)),'answer')
        deadline=clock()+25
        tick=10
        count=0
        pending=[]
        closing=False
        while clock()<deadline:
            state=lib.sc_poll()
            if state<0 or state==host.CLOSED:
                print('RTC end',state)
                break
            if state==host.ACTIVE and not closing:
                if began is None:
                    began=clock()
                    deadline=began+100
                    thread=threading.Thread(target=listen,args=(json.loads(answer)['session']['id'],),daemon=True)
                    thread.start()
                elapsed=clock()-began
                if elapsed>=count*.02:
                    pcm=audio.popleft() if audio else bytes(960)
                    host.check(lib.sc_mic(pcm,960,count*960),'mic')
                    count+=1
                while queue:
                    ev=queue.popleft()
                    obj=ev.get('item') or {}
                    if ev.get('type')=='response.output_item.done' and obj.get('type')=='function_call':
                        name=obj.get('name')
                        print('RTC simulated tool',round(elapsed,2),name if name in ('host_home','countdown') else 'other')
                        result={'host_home':'{"saved":[1]}','countdown':'timer running 30s'}.get(name,'Unavailable in test')
                        pending.append(json.dumps(dict(type='function_call_output',call_id=obj['call_id'],output=result)).encode())
                    if ev.get('type')=='response.completed' and pending:
                        for out in pending:
                            host.check(lib.sc_result(out,len(out)),'tool')
                        pending.clear()
                        host.check(lib.sc_continue(),'continue')
                if elapsed>=tick:
                    print('seconds',tick,host.stats(lib),'WS messages',ws.messages,'WS bytes',ws.total)
                    tick+=10
                if elapsed>=90:
                    closing=True
                    host.check(lib.sc_close(),'close')
            sleep(.002)
    finally:
        ended = clock()
        stop.set()
        if thread:
            thread.join(2)
        if began is not None:
            print('duration',round(ended-began,2),'tx',count,host.stats(lib),'opus bytes',lib.sc_opus_bytes(),
                  'RTC event bytes',rtc.total,'WS bytes',ws.total,'WS audio envelopes',ws.audio)
            summary(rtc,ws)
        else:
            print('RTC never active')
        lib.sc_free()
    if not closing or state != host.CLOSED:
        raise SystemExit('Incomplete Live session; partial measurements only')


if __name__=='__main__':
    run()
