import json
import sqlite3
import pytest
import math_progress as m


def sample(count=1, best=900):
    fields=dict(slot=0,round=0,band=1,streak=0,help=False,bonus=False,plan=[])
    group=dict(**fields,dailyN=count, dailyCount=0, count=0, legacy=0, wide={},
               stats={'1.0':dict(n=count,ms=0,timed=0,solo=0)})
    return json.dumps(dict(groups=[group]*5,t=2,focus=0,recent=[],mixes={},daily=None,today=False,mixed=False,days={},drills={'4@10':dict(**fields,best=best)},length=10,range=10))


def test_manual_exchange_balances_and_old_snapshots():
    s = json.loads(sample())
    for g, cost in zip(s['groups'], m.TREASURE_COSTS):
        g.update(count=cost+1, dailyCount=cost+1)
        m.validate(json.dumps(s))
        for n in (0, 1):
            g['redeemed'] = n
            m.validate(json.dumps(s))
        for n in (2, -1, 0.5, True, None):
            g['redeemed'] = n
            with pytest.raises(ValueError):
                m.validate(json.dumps(s))
        g.update(redeemed=1, rewardBase=2)
        with pytest.raises(ValueError):
            m.validate(json.dumps(s))
        g.update(redeemed=0)


def test_import_retry_compare_swap_and_retention(tmp_path):
    def send(**kw):
        return m.exchange(tmp_path,kw)
    raw=sample()
    assert send(rev=0,op='a'*32,source=raw,raw=raw)==(200,dict(rev=1))
    assert send(rev=1,op='b'*32,raw=sample(2))==(200,dict(rev=2))
    assert send(rev=1,op='b'*32,raw=sample(2))==(200,dict(rev=2))
    assert send(rev=0,op='c'*32,source=raw,raw=raw)==(200,dict(rev=2,raw=sample(2)))
    assert send(rev=1,op='d'*32,raw=sample(3))==(409,dict(rev=2,raw=sample(2)))
    for bad in [sample(1), sample(3,1200), '{}']:
        with pytest.raises(ValueError):
            send(rev=2,op='e'*32,raw=bad)
    for rev in range(2,38):
        assert send(rev=rev,op=f'{rev:032x}',raw=sample(rev+1))[0]==200
    assert send(rev=0)==(200,dict(rev=38,raw=sample(38)))
    with sqlite3.connect(tmp_path/'math-family.sqlite3') as db:
        assert db.execute('SELECT count(*) FROM imports').fetchone()==(1,)
        assert db.execute('SELECT count(*) FROM saves').fetchone()==(32,)
        assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
