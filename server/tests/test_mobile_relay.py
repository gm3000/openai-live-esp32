import pytest

import mobile_relay as relay


def test_grant(monkeypatch):
    calls=[]
    monkeypatch.setattr(relay,'control',lambda **q:calls.append(q))
    g=relay.Grants()
    cred=g.issue('one','192.168.0.9','192.168.0.120')
    name=cred['username']
    assert calls[0]['user']==name and calls[0]['password']==cred['credential']
    assert not g.consume(name,'two','192.168.0.9')
    assert not g.consume(name,'one','192.168.0.8')
    assert g.consume(name,'one','192.168.0.9')
    assert not g.consume(name,'one','192.168.0.9')
    relay.close(('session',0,None,name))
    assert calls[-1]==dict(op='drop',user=name)


def test_endpoints():
    bad='a=candidate:1 1 udp 100 192.168.0.1 123 typ host\r\na=candidate:2 1 tcp 123 1.2.3.4 80 typ host\r\n'
    with pytest.raises(RuntimeError):
        relay.endpoints(bad)
    assert relay.endpoints(bad+'a=candidate:3 1 UDP 111 1.2.3.4 5000 typ host\r\n')==['1.2.3.4:5000']
