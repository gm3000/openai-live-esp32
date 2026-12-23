"""Trusted local application SDK. No code or SQL is accepted from clients."""
from __future__ import annotations

import hashlib
import importlib
import json
import os
import sqlite3
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import home_tools

# A private dependency directory can be staged alongside the service on macOS.
deps = Path(__file__).resolve().parent.parent / 'deps16'
if deps.is_dir():
    sys.path.insert(0, str(deps))
from pydantic import BaseModel, StrictBool, conint, constr, root_validator

CN = timezone(timedelta(hours=8))
REGISTRY = {}


class Spec(BaseModel):
    name: constr(regex=r'^ui_[a-z0-9_]{1,20}$')
    label: constr(min_length=1, max_length=4)
    hint: constr(max_length=96)
    shareable: StrictBool = False
    minutes: conint(strict=True, ge=0, le=99) = 0
    rows: tuple = ()
    # An explicit subscription awards one unit, without exposing event contents.
    credit_on: constr(regex=r'^(|math_correct|focus_complete)$') = ''

    @root_validator
    def image(cls, values):
        rows = values.get('rows', ())
        if rows and (len(rows)!=16 or any(type(v)!=int or not 0<=v<=65535 for v in rows)):
            raise ValueError('16x16 mask required')
        return values


class Setting(BaseModel):
    name: str
    enabled: StrictBool
    shared: StrictBool
    minutes: conint(strict=True, ge=0, le=99)
    daily: constr(regex=r'^(?:|(?:[01][0-9]|2[0-3]):[0-5][0-9])$') = ''
    revision: conint(strict=True, ge=0)

    class Config:
        extra='forbid'


def load():
    for path in sorted(Path(__file__).parent.glob('*/plugin.py')):
        if not path.parent.name.isidentifier() or path.parent.name.startswith('_'):
            continue
        mod = importlib.import_module('.'+path.parent.name+'.plugin',__name__)
        spec = mod.SPEC
        if not isinstance(spec,Spec) or spec.name in REGISTRY or not callable(mod.render):
            raise ValueError(path.parent.name)
        if spec.label in {'秒表','倒计时','口算','购物','待办','喝水'} or any(
                spec.label==old.label for old,_ in REGISTRY.values()):
            raise ValueError('duplicate application label')
        if spec.name in {'ui_watch','ui_timer','ui_math','ui_shopping','ui_todo','ui_water','ui_open','ui_catalog'}:
            raise ValueError('reserved application id')
        REGISTRY[spec.name] = (spec,mod.render)


def file():
    return home_tools.DB.with_suffix('.apps.sqlite3')


def connect(preview=False):
    path=file()
    if not preview:
        path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        fd=os.open(path,os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,0o600)
        try:
            if os.fstat(fd).st_mode & 0o077:
                raise PermissionError('unsafe application database')
        finally:
            os.close(fd)
    db=sqlite3.connect(':memory:' if preview else path,timeout=.35,check_same_thread=False)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS config(name TEXT PRIMARY KEY, data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS counts(app TEXT, owner TEXT, day TEXT, n INTEGER,
        PRIMARY KEY(app,owner,day));
      CREATE TABLE IF NOT EXISTS clocks(owner TEXT PRIMARY KEY, data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS alarms(owner TEXT PRIMARY KEY, due INTEGER, ready INTEGER);
      CREATE TABLE IF NOT EXISTS daily(day TEXT PRIMARY KEY, due INTEGER);
    """)
    return db


@contextmanager
def transaction(memory=None):
    db=memory if memory is not None else connect()
    try:
        with db:
            db.execute('BEGIN IMMEDIATE')
            yield db
    finally:
        if memory is None:
            db.close()


def settings(db=None):
    if db is None and file().exists():
        with transaction() as conn:
            return settings(conn)
    cfg={name:Setting(name=name,enabled=True,shared=False,minutes=spec.minutes,revision=0)
         for name,(spec,_) in REGISTRY.items()}
    if db is not None:
        for name,raw in db.execute('SELECT name,data FROM config'):
            if name in cfg:
                cfg[name]=Setting.parse_raw(raw)
    return cfg


def catalog():
    return [dict(c.dict(),label=REGISTRY[n][0].label,shareable=REGISTRY[n][0].shareable)
            for n,c in settings().items()]


def configure(body):
    c=Setting.parse_obj(body)
    if c.name not in REGISTRY:
        raise ValueError('unknown')
    spec=REGISTRY[c.name][0]
    if (c.shared and not spec.shareable or bool(c.minutes)!=bool(spec.minutes)
            or c.daily and c.name!='ui_remind'):
        raise ValueError('unsupported option')
    with transaction() as db:
        if settings(db)[c.name].revision!=c.revision:
            raise FileExistsError('stale settings')
        c.revision+=1
        db.execute('INSERT OR REPLACE INTO config VALUES(?,?)',(c.name,c.json()))
        if c.name=='ui_remind' and not c.enabled:
            db.execute('DELETE FROM alarms')
    return catalog()


def owner(key):
    return 'robot' if key[0]=='robot' else hashlib.sha256(str(key[0]).encode()).hexdigest()


def stamp(epoch):
    return datetime.fromtimestamp(epoch,CN).date()


def count(db,name,who,epoch,delta):
    day=stamp(epoch).isoformat()
    db.execute('INSERT OR IGNORE INTO counts VALUES(?,?,?,0)',(name,who,day))
    db.execute('UPDATE counts SET n=max(0,n+?) WHERE app=? AND owner=? AND day=?',
               (delta,name,who,day))


def emit(db,cfg,owner_id,event,epoch):
    for name,(spec,_) in REGISTRY.items():
        if spec.credit_on==event and cfg[name].enabled:
            count(db,name,'family' if cfg[name].shared else owner_id,epoch,1)


def sweep(db,epoch,cfg):
    # Reconcile overdue work after sleep/restart; one transaction per tick.
    for who,raw in db.execute('SELECT owner,data FROM clocks').fetchall():
        c=json.loads(raw)
        if c['mode']=='down' and c['deadline']<=epoch:
            if c['focus']:
                emit(db,cfg,who,'focus_complete',c['deadline'])
            db.execute('DELETE FROM clocks WHERE owner=?',(who,))
    db.execute('DELETE FROM alarms WHERE due<?',(epoch-300,))
    db.execute('UPDATE alarms SET ready=1 WHERE due<=? AND ready=0',(epoch,))
    reminder=cfg['ui_remind']
    if reminder.enabled and reminder.daily:
        hour,minute=map(int,reminder.daily.split(':'))
        due=int(datetime.fromtimestamp(epoch,CN).replace(hour=hour,minute=minute,second=0,microsecond=0).timestamp())
        if due<=epoch<due+60 and db.execute('INSERT OR IGNORE INTO daily VALUES(?,?)',
                (str(stamp(epoch)),due)).rowcount:
            db.execute("INSERT OR IGNORE INTO alarms VALUES('robot',?,1)",(due,))
    db.execute('DELETE FROM counts WHERE day<?',(str(stamp(epoch)-timedelta(days=89)),))
    db.execute('DELETE FROM daily WHERE due<?',(epoch-172800,))


def tick():
    if file().exists():
        with transaction() as db:
            sweep(db,time.time(),settings(db))


def scheduler():
    from apscheduler.schedulers.background import BackgroundScheduler
    jobs=BackgroundScheduler(timezone=CN)
    jobs.add_job(tick,'interval',seconds=10,coalesce=True,max_instances=1)
    jobs.start()
    return jobs


class Context:
    def __init__(self,screen,name):
        self.screen=screen
        self.name=name
        self.config=screen.cfg[name]
        self.who='family' if self.config.shared else screen.who

    def week(self):
        day=stamp(self.screen.epoch)
        rows=dict(self.screen.db.execute(
            'SELECT day,n FROM counts WHERE app=? AND owner=? AND day>=?',
            (self.name,self.who,str(day-timedelta(days=6)))))
        return [rows.get(str(day-timedelta(days=i)),0) for i in reversed(range(7))]

    def add(self,delta):
        count(self.screen.db,self.name,self.who,self.screen.epoch,delta)

    def alarm(self,minutes):
        s=self.screen
        if minutes==-1:
            s.db.execute('DELETE FROM alarms WHERE owner=?',(s.who,))
        elif minutes:
            s.db.execute('INSERT OR REPLACE INTO alarms VALUES(?,?,0)',(s.who,int(s.epoch)+minutes*60))
        row=s.db.execute('SELECT due FROM alarms WHERE owner=?',(s.who,)).fetchone()
        return datetime.fromtimestamp(row[0],CN).strftime('%H:%M:%S') if row else ''

    def page(self,body,*buttons,**kwargs):
        spec=REGISTRY[self.name][0]
        title=kwargs.pop('title',spec.label)
        if (len(title)>11 or len(body)>22 or len(buttons)>3 or
                any(not 1<=len(label)<=4 for label,_ in buttons)):
            raise ValueError('page bounds')
        bars=kwargs.get('bars')
        if bars is not None and (len(bars)!=7 or any(type(n)!=int or n<0 for n in bars)):
            raise ValueError('seven non-negative bars required')
        return dict(title=title,body=body,buttons=list(buttons),image=spec.rows,**kwargs)

    def action(self,value=0):
        return dict(op=self.name,value=value)


load()
