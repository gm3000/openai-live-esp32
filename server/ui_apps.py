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

    def set(self, view, now):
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
            self.set(page('正在计时','',('停止','watch_stop')),now)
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
            paused=self.clock=='pause'
            self.set(page('已暂停' if paused else '倒计时','',('继续','resume') if paused else ('暂停','pause'),
                          ('取消','cancel')),now)
        return self.timer('watch_status' if op.startswith('watch_') else 'status',0,now)

    def run(self, req, now, preview=False):
        op=req.get('op')
        value=req.get('value',req.get('seconds',0))
        if type(value)!=int or not -9999<=value<=99999 or not isinstance(op,str):
            raise ValueError('invalid input')
        if op=='sync':
            return 'synced'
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
            self.menu=value%max(1,(len(entries)+1)//2)
            controls=entries[self.menu*2:self.menu*2+2]
            controls.append(('更多',dict(op='menu',value=self.menu+1)))
            self.set(page('应用','选择应用',*controls,ttl=12000),now)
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
        if now is None:
            now=now_ms()
        if request.get('v')!=VERSION or request.get('caps')!=CAPS:
            raise ValueError('protocol')
        seq=request.get('id')
        if type(seq)!=int or not 0<seq<=0xffffffff:
            raise ValueError('sequence')
        if key not in SCREENS and len(SCREENS)>=64:
            del SCREENS[min(SCREENS,key=lambda k:SCREENS[k].last_seen)]
        s=SCREENS.setdefault(key,Screen())
        s.last_seen=now
        s.refresh(now)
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
        return dict(s.snapshot(now),id=seq,result=note)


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
    except (TypeError,ValueError,KeyError,OverflowError,RecursionError):
        return b'E150'.ljust(960,b'\0')


def encode(view):
    mode=['','up','down','pause'].index(view['mode'])
    data=struct.pack('<4sIIBqIi',b'V150',view['id'],view['rev'],mode,view['ms'],view['ttl'],view.get('progress',-1))
    for text,size in zip([view['title'],view['body'],view['result'],*view['buttons'],'','',''],[48,96,128,20,20,20]):
        if not isinstance(text,str):
            raise ValueError()
        data+=text.encode()[:size-1].decode(errors='ignore').encode().ljust(size,b'\0')
    return data.ljust(960,b'\0')


def web(device,req,preview=False):
    if not isinstance(req,dict) or not isinstance(req.get('page'),str) or not re.fullmatch('[a-f0-9]{24}',req['page']):
        raise ValueError('page')
    result=dispatch((device,req["page"]),req,preview=preview)
    if preview:
        result["apps"]={name:label for name,(label,_) in APPS.items()}
    return result
