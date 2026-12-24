import http.client
import ipaddress
import json
import socket
import threading

import pytest

import math_recognizer
import math_voice
import mobile_server as m


@pytest.mark.parametrize('text,n', [
    ('四', 4), ('5', 5), ('两', 2), ('〇', 0), ('是八。', 8), ('等于 ６', 6),
    ('答案是九！', 9), ('是', None), ('一二', None), ('十一', 11),
    ('十', 10), ('五五', None), ('四加一', None), ('嗯', None),
    ('打开动作', None), ('不是三', None), ('三，四', None),
    ('二十一',21), (' 一百。',100), ('９９',99), ('应该是十三',13),
    ('十二，不对，是十三。',13), ('不对，是七',7), ('我说错了，十五！',15),
    ('不是八，是十八',18), ('三改成五',5), ('10,不对,答案是12',12),
    ('一百零一',101), ('1 2',None), ('-10',None), ('三十二或三十三',None),
    ('3.14',None), ('九十零',None), ('00',None), ('101',101), ('我有三只',None),
    ('一百〇九',109), ('两百',200), ('一百一十九，不对，一百二十',120),
    ('一百一',None), ('一百零十',None), ('二百零一',None), ('201',None), ('２００',200),
    ('十不对五不对六',None), ('哦不对五',None), ('十七不对',None),
])
def test_one_answer_only(text,n):
    assert math_recognizer.number(text) == n


def test_mandarin_range_and_binary_framing(monkeypatch):
    parent,child=socket.socketpair()
    class Running:
        def poll(self):
            return None
    monkeypatch.setattr(math_voice,'_worker',Running())
    monkeypatch.setattr(math_voice,'_link',parent)
    digits='零一二三四五六七八九'
    with parent,child:
        child.sendall(math_recognizer.READY)
        assert math_voice.process(b'')=={'ready':True}
        assert child.recv(4)==bytes(4)
        for i in [*range(201),None]:
            if i is not None:
                hundreds,rest=divmod(i,100)
                tens,ones=divmod(rest,10)
                chinese=digits[hundreds]+'百' if hundreds else ''
                if tens:
                    chinese+=(digits[tens] if hundreds or tens>1 else '')+'十'
                elif hundreds and ones:
                    chinese+='零'
                if ones or not i:
                    chinese+=digits[ones]
                assert math_recognizer.number(chinese)==math_recognizer.number(str(i))==i
            child.sendall(math_recognizer.encode_result(i))
            assert math_voice.process(bytes(3200))=={'digit':i}
            assert len(child.recv(3204,socket.MSG_WAITALL))==3204
        for value in [-1,201,254,255]:
            with pytest.raises(ValueError):
                math_recognizer.encode_result(value)


def test_invalid_lengths_never_launch_recognizer(monkeypatch):
    monkeypatch.setattr(math_voice, 'start', lambda: pytest.fail('unexpected launch'))
    for sample in [b'x', bytes(3000), bytes(76802), bytes(3201)]:
        with pytest.raises(ValueError):
            math_voice.process(sample)


def test_voice_is_paired_origin_only(tmp_path, monkeypatch):
    monkeypatch.setattr(m,'ROOT',tmp_path)
    monkeypatch.setattr(m,'NETWORK',ipaddress.ip_network('127.0.0.0/8'))
    monkeypatch.setattr(m,'LIMITS',m.collections.defaultdict(m.collections.deque))
    (tmp_path/'pair.txt').write_text('12345678')
    seen=[]
    def fake(pcm):
        assert not m.LOCK._is_owned()
        seen.append(pcm)
        return {'digit':7} if pcm else {'ready':True}
    monkeypatch.setattr(math_voice,'process',fake)
    server=m.Server(('127.0.0.1',0),m.Handler)
    server.files={'/math/index.html':(b'quiz','text/html')}
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    def send(path='/math/voice', data=b'', cookie='', origin=m.ORIGIN, media='application/octet-stream'):
        conn=http.client.HTTPConnection(*server.server_address,timeout=2)
        conn.request('GET' if data is None else 'POST',path,data,{
            'Host':m.ORIGIN[8:],'Origin':origin,'Cookie':cookie,'Content-Type':media})
        response=conn.getresponse()
        body=response.read()
        conn.close()
        return response.status,body,response.getheader('Set-Cookie')
    try:
        assert send('/math/',None)[0]==303
        assert send()[0]==401
        cookie=send('/pair',b'{"code":"12345678"}',media='application/json')[2].split(';')[0]
        assert send('/math/',None,cookie)[:2]==(200,b'quiz')
        assert send(cookie=cookie,origin='https://other')[0]==403
        assert send(cookie=cookie,media='application/json')[0]==415
        assert send(cookie=cookie,data=bytes(76801))[0]==400
        assert send(cookie=cookie,data=bytes(15))[0]==400
        assert not seen
        conn=http.client.HTTPConnection(*server.server_address,timeout=3)
        headers={'Host':m.ORIGIN[8:],'Origin':m.ORIGIN,'Cookie':cookie,
                 'Content-Type':'application/octet-stream'}
        conn.request('POST','/math/voice',b'',headers)
        first=conn.sock
        assert json.loads(conn.getresponse().read())=={'ready':True}
        conn.request('POST','/math/voice',bytes(16000),headers)
        assert json.loads(conn.getresponse().read())=={'digit':7}
        assert conn.sock is first
        conn.close()
        assert seen==[b'',bytes(16000)]
        monkeypatch.setattr(math_voice,'process',lambda _: (_ for _ in ()).throw(TimeoutError()))
        assert send(cookie=cookie,data=bytes(5000))[0]==503
        assert send('/logout',b'{}',cookie,media='application/json')[0]==200
        assert send(cookie=cookie)[0]==401
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
