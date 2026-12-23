import json
import struct
from contextlib import closing

import pytest
import home_tools
import lan
import ui_apps as ui


@pytest.fixture(autouse=True)
def isolated(monkeypatch,tmp_path):
    monkeypatch.setattr(ui,'SCREENS',{})
    monkeypatch.setattr(home_tools,'DB',tmp_path/'test.db')


def send(seq,op,now=1000,**args):
    return ui.dispatch('test',dict(id=seq,v=1,caps=7,op=op,**args),now)


def test_clock():
    send(1,'watch_start')
    assert send(1,'watch_start',1300)['ms']==300
    assert send(2,'hangup',1500)['mode']=='up'
    assert send(3,'watch_stop',2400)['body']=='00:00:01.4'
    assert not send(4,'sync',7400)['title']
    send(5,'start',7500,seconds=20)
    paused=send(6,'pause',10000)
    assert paused['ms']==17500
    assert send(7,'resume',20000)['ms']==17500
    assert send(8,'sync',37500)['body']=='时间到'
    assert not send(9,'sync',42500)['title']


def test_touch():
    a=send(1,'ui_math')
    args=dict(value=a['buttons'].index('15'),rev=a['rev'])
    assert 'score=1/1' in send(2,'tap',**args)['result']
    assert 'score=1/1' in send(2,'tap',**args)['result']
    assert 'stale' in send(3,'tap',**args)['result']
    assert send(4,'ui_water')['progress']==0
    assert send(5,'ui_water',value=1)['progress']==100
    assert not send(6,'hangup')['title']


def test_preview_and_list():
    req=dict(op='ui_shopping',id=1,v=1,caps=7,page='a'*24)
    assert '示例' in ui.web('preview',req,True)['body']
    assert not home_tools.DB.exists()
    assert send(1,'ui_shopping')['body']=='未开启'
    with closing(home_tools.connect()) as db:
        db.execute("INSERT INTO settings VALUES('shopping',1)")
        db.execute("INSERT INTO entries(kind,text,updated) VALUES('shopping','测试',1)")
        db.commit()
    assert send(2,'ui_shopping')['body']=='测试'
    assert '示例' in ui.web('preview',req,True)['body']


def test_packet():
    def wire(**kw):
        return (struct.pack('<4sII',b'U150',100,1)+json.dumps(kw).encode()).ljust(960,b'\0')
    assert ui.packet(wire(op='menu',v=2)).startswith(b'E150')
    assert ui.packet(wire(op='menu',caps=0)).startswith(b'E150')
    assert ui.packet(wire(op='menu')[:-1]).startswith(b'E150')
    assert ui.packet(wire(op='menu',value=[])).startswith(b'E150')
    class Pipe:
        def pack(self,kind,data):
            assert kind==lan.EVENT
            return data
        def send(self,data):
            self.reply=data
    pipe=Pipe()
    assert lan.handle_home(pipe,pipe,wire(op='menu'),None,None)
    data=pipe.reply
    assert len(data)==960
    assert struct.unpack_from('<4sIIBqIi',data)==(b'V150',1,1,0,0,12000,-1)
    assert data[301:].startswith('秒表'.encode())
    assert data[29:].startswith('应用'.encode())
