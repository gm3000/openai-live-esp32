"""One shared household math save. The database never contains pairing secrets or audio."""
import hashlib
import json
import re
import sqlite3
import time
import zlib
from contextlib import closing

MAX_BODY = 16 * 1024 * 1024
TREASURE_COSTS = (12, 9, 15, 15, 9)


def validate(raw):
    if not isinstance(raw, str) or not raw:
        raise ValueError()
    data = json.loads(raw)
    if (not isinstance(data, dict) or len(data.get('groups', [])) != 5
            or data.get('range') not in (10, 20, 100) or data.get('length') not in (5, 10)
            or not isinstance(data.get('drills'), dict) or not isinstance(data.get('days'), dict)):
        raise ValueError()
    def nat(v):
        return type(v) is int and 0 <= v < 2**53
    def check_round(r):
        if (not isinstance(r,dict) or not all(map(nat,(r['round'],r['slot'],r['band'],r['streak'],r.get('long',0),r.get('blocks',0),r.get('usedMs',0))))
                or r['band'] > 2 or r['streak'] > r['slot'] or r.get('long',0) > r['round']
                or type(r['help']) is not bool or type(r['bonus']) is not bool
                or not isinstance(r['plan'],list) or len(r['plan']) not in range(0,101,5) or r.get('blocks',0)>r['round']*19
                or len(set(r['plan'][:5])) != min(5,len(r['plan'])) or r['slot'] >= max(1,len(r['plan']))):
            raise ValueError()

    def check_counts(v):
        if not all(nat(v[k]) for k in ('n','solo','timed','ms')) or not (
                v['timed'] <= v['solo'] <= v['n'] and v['ms'] <= 30000*v['timed']):
            raise ValueError()

    if (not nat(data['t']) or data['t']>=5 or data['focus'] not in (0,2,3,4)
            or not isinstance(data['recent'],list) or len(data['recent'])>2
            or not isinstance(data['mixes'],dict) or len(data['days'])>7
            or type(data['today']) is not bool or type(data['mixed']) is not bool):
        raise ValueError()
    battles=data.get('battles',[])
    if not isinstance(battles,list) or len(battles)>30:
        raise ValueError()
    ids=set()
    for result in battles:
        if not isinstance(result,dict) or not isinstance(result.get('id'),str):
            raise ValueError()
        key=result['id']
        if (key in ids or not re.fullmatch('[a-f0-9]{32}',key)
                or not all(nat(result[k]) for k in ('skill','which','team','correct','played','total','at','ms'))
                or result['skill']>5 or result['which']>8 or result['team']>=5
                or type(result['win']) is not bool or result['range'] not in (10,20,100)
                or result['total'] not in (30,40,50,60,80,100,120,150,200)
                or not 0 < result['played'] <= result['total'] or result['correct']>result['played']
                or result['ms']>5000*result['played']
                or type(result['delta']) is not int or not -3<=result['delta']<=15):
            raise ValueError()
        ids.add(key)
    goals=data.get('goals',{})
    if not isinstance(goals,dict):
        raise ValueError()
    for k,g in goals.items():
        if (not re.fullmatch('pick[0-4]|mixed|daily|focus[234]',k) or not isinstance(g,dict)
                or not nat(g['seconds']) or g['seconds']>3599 or not nat(g['size']) or g['size'] not in range(5,101,5)):
            raise ValueError()
    for k,v in data['days'].items():
        if not k.isdecimal():
            raise ValueError()
        check_counts(v)
    if data['daily'] is not None:
        check_round(data['daily'])
    for r in data['mixes'].values():
        check_round(r)
    for g, cost in zip(data['groups'], TREASURE_COSTS):
        if not isinstance(g, dict) or not isinstance(g.get('stats'), dict) or not isinstance(g.get('wide'), dict):
            raise ValueError()
        n = g['dailyN']
        if not all(map(nat, (n,g['dailyCount'],g['count'],g.get('rewardBase',0),g['legacy']))):
            raise ValueError()
        redeemed = g.get('redeemed', 0)  # Legacy clients omit this field.
        if (not nat(redeemed) or
                g.get('rewardBase',0)+6*g['legacy']+cost*redeemed > g['count']):
            raise ValueError()
        rounds = 0
        for r in (g,*g['wide'].values()):
            check_round(r)
            rounds += r['round']
            n += 5*(r['round']+r.get('long',0)+r.get('blocks',0))+r['slot']
        if not 2*rounds <= g['count']-g['dailyCount'] <= 3*rounds:
            raise ValueError()
        for key, v in g['stats'].items():
            if not re.fullmatch(r'[0-9]{1,3}\.[0-9]{1,3}',key) or not isinstance(v,dict) or not nat(v['n']):
                raise ValueError()
            check_counts(v)
            n -= v['n']
        if n:
            raise ValueError()
    for r in data['drills'].values():
        check_round(r)
        if not nat(r.get('best',1)) or not 1<=r.get('best',1)<=30000:
            raise ValueError()
    return data


def exchange(root, request):
    """Atomic compare-and-swap. Import receipts survive reply loss and future saves."""
    rev = request['rev']
    if type(rev) is not int or rev < 0 or request.keys()-{'rev','raw','source','op'}:
        raise ValueError()
    raw = request.get('raw')
    source = request.get('source')
    op = request.get('op')
    if raw is not None:
        new = validate(raw)
        if not isinstance(op,str) or not re.fullmatch('[a-f0-9]{32}',op):
            raise ValueError()
        if source is not None:
            validate(source)
            key = hashlib.sha256(source.encode()).hexdigest()
    elif source is not None or op is not None:
        raise ValueError()
    with closing(sqlite3.connect(root/'math-family.sqlite3', timeout=4)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS saves (rev INTEGER PRIMARY KEY, created INTEGER, data BLOB)')
        db.execute('CREATE TABLE IF NOT EXISTS imports (digest TEXT PRIMARY KEY, rev INTEGER, data BLOB)')
        db.execute('CREATE TABLE IF NOT EXISTS receipts (op TEXT PRIMARY KEY, rev INTEGER)')
        row = db.execute('SELECT rev,data FROM saves ORDER BY rev DESC LIMIT 1').fetchone()
        version = row[0] if row else 0
        def current():
            return dict(rev=version,raw=zlib.decompress(row[1]).decode() if row else None)
        if raw is None:
            return 200, dict(rev=version) if rev == version else current()
        if source is not None and db.execute('SELECT 1 FROM imports WHERE digest=?',(key,)).fetchone():
            return 200, current()
        seen = db.execute('SELECT rev FROM receipts WHERE op=?',(op,)).fetchone()
        if seen:
            return 200, dict(rev=seen[0])
        if rev != version:
            return 409, current()
        if row:
            old = json.loads(zlib.decompress(row[1]))
            for a,b in zip(old['groups'],new['groups']):
                if (b['count']<a['count'] or b.get('rewardBase',0)<a.get('rewardBase',0)
                        or any(b['stats'].get(k,{}).get(field,0)<v[field]
                               for k,v in a['stats'].items() for field in ('n','solo','ms','timed'))):
                    raise ValueError()
            for k,r in old['drills'].items():
                if 'best' in r and new['drills'].get(k,{}).get('best',30001)>r['best']:
                    raise ValueError()
        version += 1
        # The durable log and the inventory snapshot must commit together.
        if new.get('battles'):
            db.execute('''CREATE TABLE IF NOT EXISTS battles (
                id TEXT PRIMARY KEY, rev INTEGER NOT NULL, played_at INTEGER NOT NULL,
                skill INTEGER, foe INTEGER, team INTEGER, operand_limit INTEGER,
                total INTEGER, played INTEGER, correct INTEGER, elapsed_ms INTEGER,
                won INTEGER, reward_units INTEGER)''')
            for b in new['battles']:
                db.execute('INSERT OR IGNORE INTO battles VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                           (b['id'],version,b['at'],b['skill'],b['which'],b['team'],b['range'],
                            b['total'],b['played'],b['correct'],b['ms'],b['win'],b['delta']))
        db.execute('INSERT INTO saves VALUES(?,?,?)',(version,int(time.time()),zlib.compress(raw.encode(),1)))
        db.execute('DELETE FROM saves WHERE rev<=?',(version-32,))
        db.execute('INSERT INTO receipts VALUES(?,?)',(op,version))
        if source is not None:
            db.execute('INSERT INTO imports VALUES(?,?,?)',(key,version,zlib.compress(source.encode(),1)))
        return 200, dict(rev=version)
