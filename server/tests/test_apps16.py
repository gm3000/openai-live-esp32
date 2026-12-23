import struct
import time

import pytest

import apps16 as a
import home_tools
import ui_apps as ui


@pytest.fixture(autouse=True)
def isolated(tmp_path,monkeypatch):
    monkeypatch.setattr(home_tools,'DB',tmp_path/'home.db')
    monkeypatch.setattr(ui,'SCREENS',{})


def call(op='sync',at=0,client='robot',boot=1,seq=None,**args):
    key=(client,boot)
    seq=seq or ui.SCREENS.get(key,ui.Screen()).last+1
    return ui.dispatch(key,dict(id=seq,v=1,caps=7,op=op,**args),now=at*1000)


def config(name,**changes):
    item=a.settings()[name].dict()
    item.update(changes)
    return a.configure(item)


def test_restore_clock_credit_and_cancel():
    assert call('ui_open',title='番茄钟',value=1)['mode']=='down'
    assert call('pause',10)['ms']==50000
    ui.SCREENS.clear()
    assert call(at=70,boot=2)['ms']==50000
    assert call('resume',80,boot=2)['title']=='番茄钟'
    assert call('hangup',90,boot=2)['mode']=='down'
    assert not call(at=100,client='mobile')['mode']
    assert call(at=130,boot=2)['body']=='时间到'
    assert call('ui_focus',136,boot=2)['bars'][-1]==1
    call('ui_focus',140,value=1)
    call('cancel',142)
    assert call('ui_focus',230)['bars'][-1]==1
    assert a.file().stat().st_mode & 0o777==0o600


def test_permissions_and_sharing():
    for _ in range(2):
        assert call('ui_habit',value=1)['bars'][-1]==1
    assert call('ui_habit',client='phone')['bars'][-1]==0
    config('ui_habit',shared=True)
    assert call('ui_habit',client='phone')['bars'][-1]==0
    call('ui_open',title='打卡',value=1)
    assert call(client='phone')['bars'][-1]==1
    call('ui_habit',client='phone',value=-1)
    assert call('ui_habit')['bars'][-1]==0
    config('ui_habit',shared=False)
    assert call('ui_habit')['bars'][-1]==1
    config('ui_habit',enabled=False)
    assert call('ui_habit',value=1)['result']=='error: disabled'
    assert not call()['title']
    with pytest.raises(ValueError):
        config('ui_focus',shared=True)
    with pytest.raises(FileExistsError):
        config('ui_habit',revision=0)
    with pytest.raises(ValueError):
        config('ui_remind',daily='24:00')


def test_points_single_use():
    call('ui_math')
    call('answer',value=15)
    assert 'error' in call('answer',value=15)['result']
    assert call('ui_stars',value=999)['bars'][-1]==1
    assert call('ui_stars',at=86400)['bars'][-2:]==[1,0]
    assert call('ui_stars',client='phone')['bars'][-1]==0


def test_preview_and_protocol():
    preview=ui.web('preview',dict(op='ui_habit',page='f'*24,id=1,v=1,caps=7,value=1),True)
    assert not a.file().exists()
    assert preview['bars'][-1]==1
    assert call('ui_habit')['bars'][-1]==0
    packet=ui.encode(preview)
    assert len(packet)==960 and packet[361:365]==b'A160'
    assert struct.unpack_from('<16H',packet,365)==preview['image']
    assert packet[403]==1
    assert 'ui_habit' not in str(call('ui_catalog',value=7)['result'])


def test_remind_once_and_daily():
    call('ui_remind',value=1)
    assert not call(at=58)['title']
    assert call(at=60)['title']=='休息提醒'
    assert not call(at=69)['title']
    call('ui_remind',at=70,value=1)
    call('ui_remind',at=71,value=-1)
    assert not call(at=131)['title']
    config('ui_remind',daily='08:03')
    assert not call(at=180,client='phone')['title']
    assert call(at=180)['title']=='休息提醒'
    assert not call(at=190)['title']


def test_scheduler_offline_and_replay(monkeypatch):
    call('ui_focus',value=1)
    monkeypatch.setattr(time,'time',lambda: 65)
    a.tick()
    a.tick()
    ui.SCREENS.clear()
    assert call('ui_focus',at=65)['bars'][-1]==1


def test_old_touch_cannot_write_to_shared_space():
    view=call('ui_habit')
    config('ui_habit',shared=True)
    result=call('tap',rev=view['rev'],value=0)
    assert result['result']=='error: stale screen'
    assert not result['bars'][-1]


def test_scaffold(tmp_path):
    import new_app
    import runpy
    p=new_app.create('stretch','伸展',tmp_path)
    assert runpy.run_path(str(p))['SPEC'].name=='ui_stretch'
    with pytest.raises(FileExistsError):
        new_app.create('stretch','伸展',tmp_path)
    with pytest.raises(ValueError):
        new_app.create('../bad','测试',tmp_path)


def test_settings_endpoint():
    import json
    from contextlib import closing
    from http.client import HTTPConnection
    from http.server import ThreadingHTTPServer
    from threading import Thread
    from camera_dashboard import Handler
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        server.host='127.0.0.1:%d'%server.server_port
        server.dashboard=None
        Thread(target=server.serve_forever,daemon=True).start()
        def http(doc=None,origin=None):
            with closing(HTTPConnection(server.host,timeout=3)) as conn:
                headers={'Content-Type':'application/json','Origin':origin or 'http://'+server.host}
                conn.request('POST' if doc else 'GET','/apps/config',json.dumps(doc) if doc else None,headers)
                result=conn.getresponse()
                return json.loads(result.read()) if result.status==200 else result.status
        try:
            current=next(x for x in http() if x['name']=='ui_focus')
            body={k:v for k,v in current.items() if k not in ('label','shareable')}
            body['minutes']=2
            assert http(body,'https://untrusted.example')==403
            assert next(x for x in http(body) if x['name']=='ui_focus')['minutes']==2
            assert http(body)==409
            assert call('ui_focus')['buttons'][0]=='2分'
        finally:
            server.shutdown()


def test_scheduler_job():
    jobs=a.scheduler()
    try:
        assert len(jobs.get_jobs())==1
        call('ui_remind',value=1)
        jobs.get_jobs()[0].func()
        with a.transaction() as db:
            assert not db.execute('SELECT * FROM alarms').fetchall()
    finally:
        jobs.shutdown()
