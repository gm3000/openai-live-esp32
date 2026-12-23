"""Bounded, per-terminal UI state. No client code, hardware commands or arbitrary URLs."""
from __future__ import annotations
from contextlib import closing
from dataclasses import dataclass, field
import json
import re
import struct
import threading
import time

import home_tools
import apps16
import sqlite3

VERSION = 1
CAPS = 7  # cards/buttons, clocks, progress
APPS = {}
LOCK = threading.RLock()
SCREENS = {}


def app(name, label):
    def register(fn):
        if not re.fullmatch(r'ui_[a-z0-9_]{1,24}', name) or name in APPS:
            raise ValueError(name)
        APPS[name] = (label, fn)
        return fn
    return register


def page(title='', body='', *buttons, **kwargs):
    return dict(title=title, body=body, buttons=list(buttons), **kwargs)


def now_ms():
    return time.monotonic_ns() // 1000000


@dataclass
class Screen:
    rev: int = 0
    until: int = 0
    view: dict = field(default_factory=page)
    actions: list = field(default_factory=list)
    clock: str = ''
    base: int = 0
    frozen: int = 0
    total: int = 0
    last_watch: int = 0
    expected: int | None = None
    points: int = 0
    rounds: int = 0
    toggled: bool = False
    last: int = 0
    replies: dict = field(default_factory=dict)
    menu: int = 0
    last_seen: int = 0
    focus: bool = False
    who: str = ''
    epoch: float = 0
    plugin: str = ''
    plugin_revision: int = 0
    memory: object = None
    db: object = None
    cfg: dict = field(default_factory=dict)

    def restore(self, now):
        row=self.db.execute('SELECT data FROM clocks WHERE owner=?',(self.who,)).fetchone()
        if not row:
            if self.clock:
                self.clock=''
                self.frozen=0
                self.focus=False
                self.set(page(),now)
            return
        c=json.loads(row[0])
        delta=round((c['deadline']-self.epoch)*1000)
        if (self.clock==c['mode'] and self.total==c['total'] and self.focus==c['focus']
                and self.frozen==c['frozen'] and (self.clock=='pause' or abs(self.base-now-delta)<500)):
            return
        self.clock=c['mode']
        self.focus=c['focus']
        self.total=c['total']
        self.frozen=c['frozen']
        self.base=now+delta
        self.expected=None
        self.show_clock(now)

    def save_clock(self,now):
        if self.clock:
            data=dict(mode=self.clock,total=self.total,focus=self.focus,frozen=self.frozen,
                      deadline=self.epoch+(self.base-now)/1000)
            self.db.execute('INSERT OR REPLACE INTO clocks VALUES(?,?)',(self.who,json.dumps(data)))
        else:
            self.focus=False
            self.db.execute('DELETE FROM clocks WHERE owner=?',(self.who,))

    def show_clock(self,now):
        if self.clock=='up':
            self.set(page('正在计时','',('停止','watch_stop')),now)
        else:
            paused=self.clock=='pause'
            title='已暂停' if paused else ('番茄钟' if self.focus else '倒计时')
            self.set(page(title,'',('继续','resume') if paused else ('暂停','pause'),
                          ('取消','cancel')),now)

    def sync(self,now):
        if self.plugin and not self.cfg[self.plugin].enabled and not self.clock:
            self.set(page(),now)
        if self.plugin and self.cfg[self.plugin].shared and not self.clock:
            until,previous,rev=self.until,self.view,self.rev
            self.run(dict(op=self.plugin),now)
            self.until=until
            if previous==self.view:
                self.rev=rev
        if not self.view['title'] and self.cfg['ui_remind'].enabled:
            if self.db.execute('DELETE FROM alarms WHERE owner=? AND ready=1',(self.who,)).rowcount:
                self.set(page('休息提醒','放松一下',('知道了','face'),ttl=8000,
                              image=apps16.REGISTRY['ui_remind'][0].rows),now)
        return 'synced'


    def set(self, view, now):
        self.plugin=""
        data = dict(view)
        buttons = data.pop('buttons')
        if len(buttons)>3:
            raise ValueError('button limit')
        self.actions = [action for _,action in buttons]
        self.rev = (self.rev+1) & 0xffffffff or 1
        self.until = now+data.pop('ttl',45000) if data.get('title') else 0
        self.view = dict(data, buttons=[label for label,_ in buttons])

    def read(self, now):
        if self.clock=='up':
            return now-self.base
        if self.clock=='down':
            return max(0,self.base-now)
        return self.frozen

    def refresh(self, now):
        if self.clock=='down' and now>=self.base:
            self.clock=''
            self.focus=False
            self.frozen=0
            self.set(page('倒计时','时间到',ttl=5000),self.base)
        if not self.clock and self.until and now>=self.until:
            self.expected=None
            self.set(page(),now)

    def snapshot(self, now):
        result=dict(self.view, v=VERSION, rev=self.rev, mode=self.clock,
                    ms=self.read(now), ttl=0 if self.clock else max(0,self.until-now))
        if self.clock in ('down','pause'):
            result['progress']=min(100,100*self.read(now)//max(1,self.total))
        return result

    def timer(self, op, seconds, now):
        if op=='status':
            return f'timer={self.clock or "idle"} seconds={(self.read(now)+999)//1000 if self.clock in ("down","pause") else 0}'
        if op=='watch_status':
            return f'stopwatch={"running" if self.clock=="up" else "stopped"} elapsed_ms={self.read(now) if self.clock=="up" else self.last_watch}'
        if op=='watch_start' and self.clock in ('','up'):
            if not self.clock:
                self.base=now
            self.clock='up'
            self.show_clock(now)
        elif op=='watch_stop' and self.clock in ('','up'):
            if self.clock:
                self.last_watch=self.read(now)
                self.clock=''
                self.set(page('本次用时',duration(self.last_watch),('再来','watch_start'),('返回','face'),ttl=5000),now)
        elif op=='start' and not self.clock and 1<=seconds<=5999:
            self.total=seconds*1000
            self.base=now+self.total
            self.clock='down'
        elif op=='pause' and self.clock=='down':
            self.frozen=self.read(now)
            self.clock='pause'
        elif op=='resume' and self.clock=='pause':
            self.base=now+self.frozen
            self.clock='down'
        elif op=='cancel' and self.clock in ('down','pause'):
            self.clock=''
            self.frozen=0
            self.set(page(),now)
        else:
            return 'error: invalid timer state'
        self.expected=None
        if self.clock in ('down','pause'):
            self.show_clock(now)
        self.save_clock(now)
        return self.timer('watch_status' if op.startswith('watch_') else 'status',0,now)

    def run(self, req, now, preview=False):
        op=req.get('op')
        value=req.get('value',req.get('seconds',0))
        if type(value)!=int or not -9999<=value<=99999 or not isinstance(op,str):
            raise ValueError('invalid input')
        if op in ('ui_catalog','ui_open'):
            names={label:name for name,(label,_) in APPS.items()}
            names.update({spec.label:name for name,(spec,_) in apps16.REGISTRY.items() if self.cfg[name].enabled})
            if op=='ui_catalog':
                items=list(names)
                if not 0<=value<len(items):
                    return 'error: page'
                name=names[items[value]]
                hint=apps16.REGISTRY[name][0].hint if name in apps16.REGISTRY else 'display'
                return f'{value+1}/{len(items)} {items[value]} {hint}'
            title=req.get('title')
            if not isinstance(title,str) or title not in names:
                return 'error: unknown or disabled app'
            op=names[title]
        if op=='sync':
            return self.sync(now)
        if op=='tap':
            if req.get('rev')!=self.rev or not 0<=value<len(self.actions):
                return 'error: stale screen'
            action=self.actions[value]
            return self.run(action if isinstance(action,dict) else {'op':action},now,preview)
        if op=='hangup':
            self.points=self.rounds=0
            self.expected=None
            if not self.clock:
                self.set(page(),now)
            return 'closed'
        if op in ('watch_start','watch_stop','watch_status','start','pause','resume','cancel','status'):
            return self.timer(op,value,now)
        if self.clock:
            return 'error: timer active'
        if op not in ('answer','math'):
            self.expected=None
        if op in ('face','reset'):
            if op=='reset':
                self.points=self.rounds=0
            self.set(page(),now)
        elif op=='menu':
            entries=[(label,name) for name,(label,_) in APPS.items()]
            entries.extend((spec.label,name) for name,(spec,_) in apps16.REGISTRY.items()
                           if self.cfg[name].enabled)
            self.menu=value%max(1,(len(entries)+1)//2)
            controls=entries[self.menu*2:self.menu*2+2]
            controls.append(('更多',dict(op='menu',value=self.menu+1)))
            self.set(page('应用','选择应用',*controls,ttl=12000),now)
        elif op in apps16.REGISTRY:
            if not self.cfg[op].enabled:
                return 'error: disabled'
            result=apps16.REGISTRY[op][1](apps16.Context(self,op),value,now)
            if isinstance(result,str):
                return result
            self.set(result,now)
            self.plugin=op
            self.plugin_revision=self.cfg[op].revision
            return 'ok '+op+' '+result['title']+' '+result['body']
        elif op in APPS:
            result=APPS[op][1](self,req,now,preview)
            if isinstance(result,str):
                return result
            self.set(result,now)
        elif op in ('card','number','score','progress','quiz','choices'):
            title=req.get('title') or ('得分' if op=='score' else '小苹果')
            text=req.get('text','')
            if not isinstance(title,str) or not isinstance(text,str):
                raise ValueError()
            progress=op=='progress'
            if progress and not 0<=value<=100:
                raise ValueError()
            if op in ('number','score','progress'):
                text=str(value)+('%' if progress else '')
            waiting=op in ('quiz','choices') or (progress and value<100)
            self.set(page(title[:11],text[:22],('返回','face'),ttl=45000 if waiting else 5000,
                          progress=value if progress else -1),now)
        elif op=='math':
            m=re.fullmatch(r'\s*([0-9]{1,2})\s*([+-])\s*([0-9]{1,2})\s*(?:=\s*\??)?\s*',req.get('title',''))
            if not m:
                return 'error: invalid math'
            a,sign,b=m.groups()
            self.expected=int(a)+(int(b) if sign=='+' else -int(b))
            opts=sorted([self.expected-1,self.expected,self.expected+1],key=lambda x:(x*31+int(a))%7)
            self.set(page(f'第 {self.rounds+1} 题',f'{a} {sign} {b} = ?',*((str(v),dict(op='answer',value=v)) for v in opts)),now)
        elif op=='answer':
            if self.expected is None:
                return 'error: no question'
            answer,self.expected=self.expected,None
            self.rounds+=1
            self.points+=int(value==answer)
            if value==answer:
                apps16.emit(self.db,self.cfg,self.who,'math_correct',self.epoch)
            self.set(page('答对了' if value==answer else '再接再厉',f'答案 {answer}  得分 {self.points}/{self.rounds}',('再来','ui_math'),('返回','face'),ttl=5000),now)
            return f'correct={int(value==answer)} expected={answer} score={self.points}/{self.rounds}'
        else:
            return 'error: unsupported'
        return 'ok '+op


def duration(ms):
    s=ms//1000
    return f'{s//3600:02}:{s//60%60:02}:{s%60:02}.{ms//100%10}'


@app('ui_watch','秒表')
def watch(screen,req,now,preview):
    return screen.timer('watch_start',0,now)


@app('ui_timer','倒计时')
def timer(screen,req,now,preview):
    return page('倒计时','选择时长',*((f'{m}分',dict(op='start',seconds=m*60)) for m in (1,3,5)))


@app('ui_math','口算')
def math(screen,req,now,preview):
    n=screen.rounds
    return screen.run(dict(op='math',title=f'{(7+n*7)%20}+{(8+n*3)%15}'),now)


def listing(kind,label):
    @app('ui_'+kind,label)
    def items(screen,req,now,preview):
        if preview:
            rows=['示例 · 苹果','示例 · 牛奶']
        else:
            with closing(home_tools.connect()) as db:
                if not home_tools.enabled(db,kind):
                    return page(label,'未开启',('返回','menu'))
                rows=[row[0] for row in db.execute('SELECT text FROM entries WHERE kind=? AND done=0 ORDER BY id DESC LIMIT 100',(kind,))]
        i=req.get('value',0)%max(1,len(rows))
        if not rows:
            return page(label,'暂无记录',('刷新','ui_'+kind),('返回','menu'))
        def move(delta):
            return dict(op='ui_'+kind,value=i+delta)
        return page(f'{label} {i+1}/{len(rows)}',rows[i][:20],('上一项',move(-1)),('下一项',move(1)),('返回','menu'),ttl=20000)
listing('shopping','购物')
listing('todo','待办')


@app('ui_water','喝水')
def options(screen,req,now,preview):
    if req.get('value')==1:
        screen.toggled=not screen.toggled
    return page('喝水','已完成' if screen.toggled else '喝一杯水',
                ('撤销' if screen.toggled else '完成', dict(op='ui_water',value=1)),
                ('返回','menu'),('关闭','face'),progress=100 if screen.toggled else 0)


def dispatch(key,request,now=None,preview=False):
    with LOCK:
        if preview:
            key=('preview',key)
        epoch=time.time() if now is None else now/1000
        if now is None:
            now=now_ms()
        if request.get('v')!=VERSION or request.get('caps')!=CAPS:
            raise ValueError('protocol')
        seq=request.get('id')
        if type(seq)!=int or not 0<seq<=0xffffffff:
            raise ValueError('sequence')
        if key not in SCREENS and len(SCREENS)>=64:
            oldest=min(SCREENS,key=lambda k:SCREENS[k].last_seen)
            old=SCREENS.pop(oldest)
            if old.memory is not None:
                old.memory.close()
        s=SCREENS.setdefault(key,Screen())
        if preview and s.memory is None:
            s.memory=apps16.connect(True)
        s.who=apps16.owner(key)
        s.epoch=epoch
        s.last_seen=now
        try:
            with apps16.transaction(s.memory) as db:
                s.db=db
                s.cfg=apps16.settings(db)
                s.refresh(now)
                apps16.sweep(db,epoch,s.cfg)
                s.restore(now)
                if s.plugin and s.plugin_revision!=s.cfg[s.plugin].revision:
                    # An old tap must never be applied to a newly shared scope.
                    if s.cfg[s.plugin].enabled:
                        s.run(dict(op=s.plugin),now,preview)
                    else:
                        s.set(page(),now)
                if seq in s.replies:
                    note=s.replies[seq]
                elif seq<=s.last:
                    note='error: stale request'
                else:
                    note=s.run(request,now,preview)
                    s.last=seq
                    s.replies[seq]=note
                    if len(s.replies)>16:
                        del s.replies[next(iter(s.replies))]
                alarm=db.execute('SELECT due FROM alarms WHERE owner=?',(s.who,)).fetchone()
                delay=max(1,min(30,int(alarm[0]-epoch))) if alarm and not s.view['title'] else 30
                return dict(s.snapshot(now),id=seq,result=note,poll=delay)
        except Exception:
            SCREENS.pop(key,None)
            if s.memory is not None:
                s.memory.close()
            raise
        finally:
            s.db=None


def packet(data):
    if data[:4]!=b'U150':
        return None
    try:
        boot,seq=struct.unpack_from('<II',data,4)
        req=json.loads(data[12:].split(b'\0',1)[0])
        if len(data)!=960 or not isinstance(req,dict) or req.get("v",1)!=VERSION or req.get("caps",7)!=CAPS:
            raise ValueError()
        view=dispatch(('robot',boot),dict(req,id=seq,v=VERSION,caps=CAPS))
        return encode(view)
    except (TypeError,ValueError,KeyError,OverflowError,RecursionError,sqlite3.Error,OSError):
        return b'E150'.ljust(960,b'\0')


def encode(view):
    mode=['','up','down','pause'].index(view['mode'])
    data=struct.pack('<4sIIBqIi',b'V150',view['id'],view['rev'],mode,view['ms'],view['ttl'],view.get('progress',-1))
    for text,size in zip([view['title'],view['body'],view['result'],*view['buttons'],'','',''],[48,96,128,20,20,20]):
        if not isinstance(text,str):
            raise ValueError()
        data+=text.encode()[:size-1].decode(errors='ignore').encode().ljust(size,b'\0')
    # Legacy devices ignore these previously zero-filled bytes.
    image=view.get('image') or (0,)*16
    bars=view.get('bars') or (0,)*7
    data+=struct.pack('<4s16H7B',b'A160',*image,*(min(n,255) for n in bars))
    data+=bytes([view.get('poll',30)])
    return data.ljust(960,b'\0')


def web(device,req,preview=False):
    if not isinstance(req,dict) or not isinstance(req.get('page'),str) or not re.fullmatch('[a-f0-9]{24}',req['page']):
        raise ValueError('page')
    result=dispatch((device,req["page"]),req,preview=preview)
    if preview:
        result["apps"]={name:label for name,(label,_) in APPS.items()}
        result["apps"].update({name:spec.label for name,(spec,_) in apps16.REGISTRY.items()})
    return result
