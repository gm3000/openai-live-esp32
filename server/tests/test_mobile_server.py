import http.client
import ipaddress
import json
import threading

import pytest
import mobile_server as m


@pytest.fixture(autouse=True)
def isolate(tmp_path,monkeypatch):
    monkeypatch.setattr(m,'ROOT',tmp_path)
    monkeypatch.setattr(m.broker,'read_profile',lambda:dict(name='试验',household='虚构'))
    monkeypatch.setattr(m.home_tools,'DB',tmp_path/'private.db')
    m.CALLS.clear()
    m.LIMITS.clear()
    (tmp_path/'pair.txt').write_text('00001234')


def test_isolated_offer(monkeypatch):
    sdp='v=0\r\nm=audio 9 RTP/AVP 111\r\nm=application 9 UDP/DTLS/SCTP webrtc-datachannel\r\n'
    def fake(body):
        session=json.loads(body)['session']
        assert '虚构' in session['instructions']
        tools=session['delegation']['responses']['tools']
        assert {v.get('name') for v in tools}=={'set_expression','stage','clock','host_home','countdown',None}
        return json.dumps(dict(session=dict(id='a',secret='do not share'),transport=dict(type='webrtc',sdp=sdp)))
    monkeypatch.setattr(m.host,'signal_offer',fake)
    assert m.negotiate(sdp)[0]==sdp
    with pytest.raises(ValueError):
        m.negotiate(sdp+'m=video 9 RTP/AVP 120\r\n')


def test_pairing(monkeypatch):
    monkeypatch.setattr(m,'NETWORK',ipaddress.ip_network('127.0.0.0/8'))
    monkeypatch.setattr(m,'negotiate',lambda sdp:('v=0',None))
    server=m.Server(('127.0.0.1',0),m.Handler)
    t=threading.Thread(target=server.serve_forever,daemon=True)
    t.start()
    def send(path,data,cookie='',origin=m.ORIGIN):
        c=http.client.HTTPConnection(*server.server_address,timeout=2)
        c.request('POST',path,json.dumps(data),{'Content-Type':'application/json','Host':m.ORIGIN[8:],'Origin':origin,'Cookie':cookie})
        r=c.getresponse()
        body=json.loads(r.read())
        c.close()
        return r.status,r.getheader('Set-Cookie'),body
    try:
        assert send('/offer',{})[0]==401
        assert send('/turn',{})[0]==401
        assert send('/pair',{'code':'00001234'},origin='https://other')[0]==403
        assert send('/pair',{'code':'11111111'})[0]==403
        status,header,_=send('/pair',{'code':'00001234'})
        assert status==200 and all(s in header for s in ['HttpOnly','Secure','SameSite=Strict'])
        cookie=header.split(';')[0]
        endpoint='/math/progress'
        assert send(endpoint,dict(rev=0))[0]==401
        assert send(endpoint,dict(rev=0),cookie,origin='https://other')[0]==403
        assert send(endpoint,dict(rev=0),cookie)[2]==dict(rev=0)
        assert send(endpoint,dict(rev=0,raw='{}',op='0'*32),cookie)[0]==400
        assert send(endpoint,dict(rev=0,env='test'),cookie)[0]==400
        req=dict(op='menu',v=1,caps=7,id=1,page='c'*24)
        assert send('/ui',req)[0]==401
        assert send('/ui',req,cookie,origin='https://other')[0]==403
        status,_,screen=send('/ui',req,cookie)
        assert status==200 and screen['title']=='应用' and 'apps' not in screen
        assert send('/home',{},cookie)[0]==409
        assert send('/offer',dict(grant='invalid'),cookie)[0]==403
        status,_,body=send('/offer',dict(sdp='test'),cookie)
        assert status==200 and set(body)=={'sdp','session'}
        assert send('/close',dict(session='other'),cookie)[0]==409
        assert send('/close',body,cookie)[0]==200
        assert send('/logout',{},cookie)[0]==200
        assert send('/offer',{},cookie)[0]==401
        for _ in range(6):
            status=send('/pair',{'code':'12345678'})[0]
        assert status==429
    finally:
        server.shutdown()
        server.server_close()
        t.join()


def test_home():
    client=m.home_tools.DirectHome('only-mobile')
    with m.home_tools.connect() as db:
        db.execute("INSERT INTO settings VALUES ('shopping',1)")
    payload=dict(call='a1',delegation='d1',args=json.dumps(dict(kind='shopping',op='add',id=0,text='模拟')))
    assert 'error' not in m.home(client,payload)
    assert m.home(client,payload)['error']=='already_handled'
