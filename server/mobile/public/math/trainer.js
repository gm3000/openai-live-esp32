// Runs in both the paired site and the offline browser preview.
const Trainer=(()=>{
  const types=[
    {name:'点点',skill:'瞬间识数',intro:[3,5,2,7,4]},
    {name:'双双',skill:'分与合',intro:[[8,3],[5,1],[9,4],[6,2],[7,5]]},
    {name:'加加',skill:'加法',intro:[[2,3],[4,2],[3,5],[7,6],[10,10]]},
    {name:'减减',skill:'减法',intro:[[6,2],[9,5],[8,3],[5,2],[10,3]]},
    {name:'满满',skill:'凑十',intro:[7,5,4,8,2]}
  ]
  const ranges=[10,20,100]
  // Each current-rate treasure reserves its cost from the lifetime count.
  // Direct battle prizes add the same credit and reservation together.
  const treasures=[
    {name:'海蓝宝石',cost:12},
    {name:'月亮石',cost:9},
    {name:'金苹果',cost:15},
    {name:'紫水晶',cost:15},
    {name:'星星勋章',cost:9}
  ]
  // Lifetime counts validate completed rounds. Only spendable rewards restart.
  function clearRewards(s){
    return {...s,reward:0,groups:s.groups.map(g=>({...g,legacy:0,redeemed:0,rewardBase:g.count}))}
  }
  function stock(t,g,total=g.count){
    const buddies=total-(g.rewardBase??0)-g.legacy*6-g.redeemed*treasures[t].cost
    return {buddies,items:g.legacy+g.redeemed}
  }
  function redeem(s,t,quantity){
    if(s.tab!=='intro'||!Number.isInteger(t)||!s.groups[t]||
       !Number.isSafeInteger(quantity)||quantity<1||
       stock(t,s.groups[t]).buddies<quantity*treasures[t].cost)return null
    return {...s,groups:s.groups.map((g,i)=>i===t?{...g,redeemed:g.redeemed+quantity}:g)}
  }
  const starts={
    20:[null,[[12,5],[14,3],[15,8],[18,6],[20,9]],
      [[8,5],[9,7],[6,4],[12,3],[14,11]],[[14,6],[19,5],[12,7],[20,4],[17,9]]],
    100:[null,[[35,20],[42,9],[57,32],[80,4],[100,70]],
      [[24,13],[30,25],[19,8],[46,14],[65,55]],[[48,23],[60,20],[42,8],[100,36],[83,57]]]
  }
  const dayMs=86400000,slowMs=4000,fastMs=2500
  function day(ms){
    const d=new Date(ms)
    return Date.UTC(d.getFullYear(),d.getMonth(),d.getDate())/dayMs
  }
  const width=(t,range)=>t===0||t===4?10:range
  // Both operands are in range. Subtractions stay non-negative.
  const firstB=t=>t===0||t===4?0:1
  const lastB=(t,a,limit)=>[0,a-1,limit,a,a<10?0:-1][t]
  const answerLimit=(s,q=question(s))=>width(q.t,s.today?s.daily.limit:s.range)*(q.t===2?2:1)
  function fact(t,a,b=0){
    const expression=[['?'],[a,'=',b,'+','?'],[a,'+',b,'=','?'],[a,'−',b,'=','?'],[a,'+','?','=',10]][t]
    const answer=[a,a-b,a+b,a-b,10-a][t]
    const size=t===2?a+b:t===4?Math.min(a,10-a)*2:a
    return {t,id:a+'.'+b,a,b,answer,expression,size}
  }
  // Build only the decks actually used. Keys stay stable across ranges.
  const cache=new Map()
  function deck(t,range){
    const limit=width(t,range),key=t+'@'+limit
    if(cache.has(key))return cache.get(key)
    const entries=new Map()
    for(let a=1;a<=limit;a++){
      const end=lastB(t,a,limit)
      for(let b=firstB(t);b<=end;b++){
        const q=fact(t,a,b)
        entries.set(q.id,q)
      }
    }
    cache.set(key,entries)
    return entries
  }
  const decks=types.map((_,t)=>deck(t,10))
  function lookup(t,id,limit=100){
    if(typeof id!=='string'||!/^\d{1,3}\.\d{1,3}$/.test(id))return
    const [a,b]=id.split('.').map(Number)
    if(!a||a>width(t,limit)||b<firstB(t)||!(b<=lastB(t,a,limit)))return
    const q=fact(t,a,b)
    if(q.id===id)return q
  }
  function round(){
    return {round:0,slot:0,plan:[],streak:0,help:false,bonus:false,band:1}
  }
  function newDay(now=Date.now()){
    return {...round(),day:day(now),limit:10}
  }
  function fresh(){
    return {tab:'intro',t:2,range:10,length:10,today:false,daily:null,mixed:false,mixes:{},focus:0,drills:{},reward:0,days:{},recent:[],
      groups:types.map(()=>({...round(),count:0,legacy:0,redeemed:0,wide:{},dailyN:0,dailyCount:0,stats:{}}))}
  }
  const sizes=Array.from({length:20},(_,i)=>(i+1)*5)
  const goalKey=s=>s.today?'daily':s.mixed?'mixed':s.focus?'focus'+s.focus:'pick'+s.t
  function goal(s){
    const size=s.focus===4?10:s.mixed||!s.today&&!s.focus&&[2,3].includes(s.t)?s.length:5
    return s.goals?.[goalKey(s)]??{size,seconds:0}
  }
  const balanced=plan=>Math.abs(2*plan.filter(id=>id.startsWith('2|')).length-plan.length)<=1
  function single(s,t=s.t){
    const g=s.groups[t]
    return width(t,s.range)===10?g:g.wide[s.range]
  }
  const drillKey=s=>s.focus+'@'+s.range
  const current=s=>s.today?s.daily:s.mixed?s.mixes[s.range]:s.focus?s.drills[drillKey(s)]:single(s)
  const shared=s=>s.today||s.mixed||s.focus
  const stage=v=>v?.automatic?3:v?.level===3?2:v?.level===2?1:0
  const stages=['陌生','掌握','熟练','自动化']
  function crossing(q){
    if(q.t===2)return q.a%10+q.b%10>=10||q.a%100+q.b%100>=100
    if(q.t===3)return q.a%10<q.b%10||q.a%100<q.b%100
    return false
  }
  // Split the second operand at a whole ten. At an exact ten, take one ten apart.
  function bridge(q){
    if(!crossing(q))return null
    const {a,b,t}=q
    const step=t===2?10-a%10:a%10
    if(!step&&b>=10)return {first:b-b%10,rest:b%10}
    if(!step)return {base:a-10,rest:10,borrow:true}
    return {first:step,rest:b-step}
  }
  // The saved dailyN / dailyCount fields track work outside the single-skill rounds.
  const played=g=>[g,...Object.values(g.wide)].reduce((n,r)=>n+(r.round+(r.long||0)+(r.blocks||0))*5+r.slot,g.dailyN)
  const code=q=>q.t+'|'+q.id
  function dailyFact(key,range){
    if(typeof key!=='string'||!(/^[0-4]\|/.test(key)))return
    return lookup(+key[0],key.slice(2),range)
  }
  function question(s){
    const r=current(s)
    if(s.mixed||s.focus)return dailyFact(r.plan[r.slot],s.range)
    return s.today?dailyFact(r.plan[r.slot],r.limit):lookup(s.t,r.plan[r.slot],s.range)
  }
  function difficulty(q,limit){
    if(limit===10)return q.size<=5?0:q.size<=7?1:2
    if(q.size<=(limit===20?10:20))return 0
    const carry=q.t===2?q.a%10+q.b%10>=10:q.a%10<q.b%10
    return carry?2:1
  }
  // Pick the best eligible prompt in one pass, even for 100以内.
  function choose(s,t,limit,slot,chosen,now,special=false){
    const g=s.groups[t],n=played(g),r=width(t,limit)===10?g:g.wide[limit]
    const adaptive=special||s.focus===4?current(s):s.mixed?s.mixes[limit]:null
    const target=adaptive?.band??r.band
    const band=chosen.length?target:Math.max(0,target-1)
    // Include a larger sum in a later new slot without displacing due reviews.
    const stretch=t===2&&slot==='new'&&chosen.length>=2&&!chosen.some(q=>q.t===2&&q.size>limit)
    const date=day(now)
    const priorities=slot==='review'?['review','spaced','new','later']:[...new Set([slot,'new','spaced','review','later'])]
    const blocked=new Set(chosen.map(code))
    for(const key of s.recent.slice(0,Math.max(0,2-chosen.length)))blocked.add(key)
    let best,score=Infinity
    for(const q of deck(t,limit).values()){
      if((special&&!crossing(q))||blocked.has(code(q)))continue
      const old=g.stats[q.id]
      const recheck=old?.recheck&&date>=old.recheck
      const due=old&&(old.weak==='help'||recheck||old.due<=Math.floor(n/5)||
        date-day(old.last)>=old.due-Math.floor((old.index-1)/5))
      const kind=!old?'new':!due?'later':old.weak||recheck?'review':'spaced'
      const mix=((q.a*37+q.b*61)*(date%997+17+t*31)+n*103)%997
      const order=old?old.due+old.index/(1+n)+stage(old)*.25:
        Math.abs(difficulty(q,width(t,limit))-band)*3+(q.answer===chosen.at(-1)?.answer?1:0)+mix/997
      const priority=2*priorities.indexOf(kind)+Number(stretch&&!old&&q.size<=limit)
      const candidate=priority*(n+20)+order
      if(candidate<score){score=candidate;best=q}
    }
    // Small decks (e.g. nine complements to ten) can cycle in a long round.
    if(!best&&chosen.length>5)return choose(s,t,limit,slot,chosen.slice(-5),now,special)
    return best
  }
  function plan(s,t,now){
    const r=single(s,t),limit=width(t,s.range)
    const chosen=[]
    if(!r.round){
      const intro=limit===10?types[t].intro:starts[limit][t]
      const first=intro.map(v=>Array.isArray(v)?fact(t,...v):fact(t,v))
      if(!first.some(q=>s.groups[t].stats[q.id]))chosen.push(...first)
    }
    const length=goal(s).size
    while(chosen.length<length){
      const slot=[1,4].includes(chosen.length%5)?'review':'new'
      chosen.push(choose(s,t,s.range,slot,chosen,now))
    }
    return chosen.map(q=>q.id)
  }
  function mixedPlan(s,now){
    // Alternate the extra question and the reward between the two teams.
    const n=current(s).round,a=2+n%2,b=5-a
    const order=n%4<2?[a,b,b,a,a]:[a,b,a,a,b]
    const length=goal(s).size
    order.push(b,a,b,b,a)
    while(order.length<length)order.push(...order.slice(0,10))
    order.length=length
    if(s.focus===4){
      for(let i=order.length-1;i>0;i--){
        const j=Math.floor(Math.random()*(i+1))
        const tmp=order[i]
        order[i]=order[j]
        order[j]=tmp
      }
    }
    const selected=[]
    for(const t of order){
      const seen=selected.filter(q=>q.t===t).length
      selected.push(choose(s,t,s.range,seen===1||seen===4?'review':'new',selected,now))
    }
    return selected.map(code)
  }
  function drillPlan(s,now){
    const chosen=[]
    while(chosen.length<goal(s).size){
      const slot=[1,4].includes(chosen.length%5)?'review':'new'
      chosen.push(choose(s,s.focus,s.range,slot,chosen,now,true))
    }
    return chosen.map(code)
  }
  function dailyPlan(s,now){
    const r=s.daily,selected=[]
    const date=day(now),pending=[]
    for(const [t,g] of s.groups.entries()){
      for(const [id,v] of Object.entries(g.stats)){
        const q=lookup(t,id,r.limit)
        if(!q||s.recent.includes(code(q))&&day(v.last)===date)continue
        const due=v.recheck&&v.recheck<=date
        if(v.weak||due)pending.push({q,v,due})
      }
    }
    pending.sort((a,b)=>Number(!!b.due)-Number(!!a.due)||
      Number(b.v.weak==='help')-Number(a.v.weak==='help')||a.v.last-b.v.last)
    // Warm up with all five skills. Personalize the middle set and final review.
    if(r.round===1){
      for(const {q,v,due} of pending){
        if(q.t!==2&&q.t!==3||selected.length>=2||day(v.last)===date)continue
        const swap=q.t===2&&due&&!v.weak?lookup(2,q.b+'.'+q.a,r.limit):null
        const next=swap&&!s.recent.includes(code(swap))&&!(s.groups[2].stats[swap.id]?.last>=v.last)?swap:q
        if(!selected.some(item=>code(item)===code(next)))selected.push(next)
      }
    }
    if(r.round===2)selected.push(...pending.slice(0,3).map(item=>item.q))
    const needs=t=>pending.filter(item=>item.q.t===t).length
    const harder=needs(2)>needs(3)?2:3
    const order=[[0,1,4,2,3],[harder,5-harder,harder,1,5-harder],[4,2,3,1,0]][r.round]
    const initial=selected.length
    while(selected.length<goal(s).size){
      const t=order[(selected.length-initial)%order.length]
      const slot=selected.length===1?'review':r.round===2?'spaced':'new'
      selected.push(choose(s,t,r.limit,slot,selected,now))
    }
    return selected.map(code)
  }
  function record(s,r,q,elapsed,now){
    const g=s.groups[q.t],old=g.stats[q.id]
    const solo=!r.help
    const timed=solo&&Number.isFinite(elapsed)&&elapsed>=0&&elapsed<=30000
    const ms=timed?Math.round(elapsed):0
    if(s.focus===4){
      if(solo)r.run.solo++
      if(timed&&ms>0){r.run.ms+=ms;r.run.timed++}
    }
    const previous=old?.level||0
    const weak=!solo?'help':!timed?(old?.weak||''):ms>slowMs?'slow':''
    const level=weak?0:timed?Math.min(3,previous+1):previous
    const improved=!!old?.weak&&!weak
    const index=played(g)+1
    const fast=timed&&ms<=fastMs
    const automatic=weak?false:!timed?!!old?.automatic:
      level===3&&fast&&(!!old?.automatic||old?.fastDay<day(now))
    const mastered=level>=2&&!old?.mastered&&previous<2
    if(improved||mastered)r.bonus=true
    if(shared(s))g.dailyN++
    g.stats[q.id]={
      n:(old?.n||0)+1,solo:(old?.solo||0)+Number(solo),
      ms:(old?.ms||0)+ms,timed:(old?.timed||0)+Number(timed),
      last:now,index,level,weak,automatic,
      mastered:!!old?.mastered||previous>=2||level>=2,
      fastDay:fast?day(now):!timed&&!weak?old?.fastDay:undefined,
      recheck:weak||improved?day(now)+1:old?.recheck>day(now)?old.recheck:0,
      due:Math.floor((index-1)/5)+(weak==='help'?1:automatic?16:Math.max(2,2**level))
    }
    s.recent=[code(q),...s.recent.slice(0,1)]
    const today=day(now)
    const d=s.days[today]??={n:0,solo:0,ms:0,timed:0}
    d.n++
    if(solo)d.solo++
    if(timed){d.ms+=ms;d.timed++}
    for(const key of Object.keys(s.days))if(+key<today-6||+key>today)delete s.days[key]
    return improved?'breakthrough':mastered?'mastered':''
  }
  // Keep battle attempts out of unfinished sets, speed records and round bonuses.
  function recordBattle(s,answers,now){
    const batch={...s,mixed:true,focus:0}
    for(const {q,ok,ms} of answers)record(batch,{help:!ok},q,ms,now)
    s.recent=batch.recent
  }
  function transition(prev,action,elapsed=null,now=Date.now()){
    const s=JSON.parse(JSON.stringify(prev))
    s.msg='';s.effect=''
    if(action.startsWith('range')){
      const limit=+action.slice(5)
      if(s.tab!=='intro'||!ranges.includes(limit))return s
      if(limit!==10)for(const t of [1,2,3])s.groups[t].wide[limit]??=round()
      s.range=limit
      return s
    }
    if(action==='focus2'||action==='focus3'||action==='focus4'){
      s.focus=Number(action.at(-1));s.today=false;s.mixed=false
      const r=s.drills[drillKey(s)]??=round()
      if(!r.plan.length){
        r.plan=s.focus===4?mixedPlan(s,now):drillPlan(s,now)
        if(s.focus===4)r.run={solo:0,timed:0,ms:0}
      }
      s.tab='play';s.reward=0
      return s
    }
    if(action==='mixed'){
      s.focus=0
      s.today=false;s.mixed=true
      const r=s.mixes[s.range]??=round()
      if(!r.plan.length)r.plan=mixedPlan(s,now)
      s.tab='play';s.reward=0
      return s
    }
    if(action==='daily'){
      if(s.daily?.day!==day(now))s.daily=newDay(now)
      const r=s.daily
      if(r.round===3)return s
      if(!r.plan.length){
        r.limit=s.range
        s.today=true;s.mixed=false;s.focus=0
        r.plan=dailyPlan(s,now)
      }
      s.today=true;s.mixed=false;s.focus=0;s.tab='play';s.reward=0
      return s
    }
    if(/^pick[0-4]$/.test(action)){
      s.t=Number(action.slice(4))
      s.today=false;s.mixed=false;s.focus=0
      const r=single(s)
      if(!r.plan.length)r.plan=plan(s,s.t,now)
      s.tab='play';s.reward=0
      return s
    }
    if(action==='back'){s.tab='intro';s.reward=0;return s}
    if(s.tab!=='play')return s
    const r=current(s),q=question(s)
    if(action!=='hint'&&(!/^(0|[1-9]\d{0,2})$/.test(action)||Number(action)>answerLimit(s,q)))return s
    if(action==='hint'||Number(action)!==q.answer){
      const wrong=Number(action)
      r.again=r.help
      r.cue=(q.t===2&&wrong===Math.abs(q.a-q.b)||q.t===3&&wrong===q.a+q.b)?'sign':
        Math.abs(wrong-q.answer)===1?'one':''
      r.help=true;r.streak=0
      return s
    }
    const milestone=record(s,r,q,elapsed,now)
    const length=r.plan.length
    r.streak=r.help?0:r.streak+1
    s.effect=milestone||(r.streak===length?'perfect':r.streak===3?'streak':r.help?'solved':'happy')
    s.msg={mastered:'学会新题啦',breakthrough:'这题会啦',perfect:'全对啦',streak:'连对三题',solved:'算出来啦',happy:'答对啦'}[s.effect]
    r.help=false;r.again=false;r.cue=''
    if(++r.slot===length){
      if(!shared(s)&&length===10&&[2,3].includes(s.t))r.long=(r.long||0)+1
      else if(!shared(s)&&length>5)r.blocks=(r.blocks||0)+length/5-1
      if(!s.today){
        const stats=r.plan.map(id=>shared(s)?s.groups[id[0]].stats[id.slice(2)]:s.groups[s.t].stats[id])
        if(stats.filter(v=>v.level>0).length>=length*.8)r.band=Math.min(2,r.band+1)
        if(stats.filter(v=>v.weak).length>=length*.6)r.band=Math.max(0,r.band-1)
      }
      s.earnedBy=shared(s)?+r.plan[0][0]:s.t
      const team=s.groups[s.earnedBy]
      s.reward=r.bonus||r.streak===length?3:2
      if(s.focus===4){
        const {solo,timed,ms}=r.run
        const avg=timed?Math.round(ms/timed):null
        const eligible=solo>=Math.ceil(length*.9)&&timed===solo
        const record=eligible&&!!r.best&&avg<r.best
        if(eligible&&(!r.best||record))r.best=avg
        if(record)s.reward++
        r.lastRun={solo,timed,avg,eligible,record,length}
        delete r.run
      }
      team.count+=s.reward
      if(shared(s))team.dailyCount+=s.reward
      delete r.usedMs
      r.slot=0;r.plan=[];r.round++;r.streak=0;r.bonus=false
      s.tab='end'
    }
    return s
  }
  function encode({t,range,length,goals,today,daily,mixed,mixes,focus,drills,days,groups,recent,battles}){
    return JSON.stringify({t,range,length,goals,today,daily,mixed,mixes,focus,drills,days,groups,recent,battles})
  }
  function decode(raw){
    const s=fresh()
    if(!raw)return s
    const saved=JSON.parse(raw)
    const nat=n=>Number.isSafeInteger(n)&&n>=0
    function check(ok){if(!ok)throw Error('invalid progress')}
    function counters(c){
      check([c.n,c.solo,c.ms,c.timed].every(nat)&&c.timed<=c.solo&&c.solo<=c.n&&c.ms<=30000*c.timed)
    }
    function validate(r,resolve){
      check(r.usedMs===undefined||nat(r.usedMs))
      check([r.round,r.slot,r.band,r.streak].every(nat)&&r.slot<100&&r.band<=2&&r.streak<=r.slot&&
        typeof r.help==='boolean'&&typeof r.bonus==='boolean')
      check(Array.isArray(r.plan)&&(sizes.includes(r.plan.length)&&r.slot<r.plan.length||!r.plan.length&&!r.slot&&!r.help)&&
        new Set(r.plan.slice(0,5)).size===Math.min(5,r.plan.length)&&r.plan.every(resolve)&&r.plan.every((x,i)=>!i||r.plan[i-1]!==x))
    }
    check(nat(saved.t)&&saved.t<types.length&&Array.isArray(saved.groups)&&saved.groups.length===types.length)
    check(Object.getPrototypeOf(saved.days)===Object.prototype&&Object.keys(saved.days).length<=7)
    for(const [key,d] of Object.entries(saved.days)){check(nat(+key));counters(d)}
    if(saved.length===undefined){
      // Preserve awards earned at the original six-partner rate exactly once.
      saved.length=10
      saved.groups.forEach((g,t)=>{g.legacy=t===2||t===3?Math.floor(g.count/6):0})
    }
    check([5,10].includes(saved.length))
    if(saved.goals!==undefined){
      check(Object.getPrototypeOf(saved.goals)===Object.prototype)
      for(const [key,g] of Object.entries(saved.goals)){
        check(/^(pick[0-4]|mixed|daily|focus[234])$/.test(key)&&sizes.includes(g.size)&&nat(g.seconds)&&g.seconds<=3599)
      }
    }
    if(saved.range===undefined){
      // Migrate the original 17.2 snapshot in memory. Never clear a corrupt save.
      saved.range=10;saved.daily=null;saved.today=false;saved.recent=[]
      for(const g of saved.groups)Object.assign(g,{streak:0,wide:{},dailyN:0,dailyCount:0})
    }
    check(ranges.includes(saved.range)&&typeof saved.today==='boolean'&&(!saved.today||saved.daily))
    if(saved.mixed===undefined){saved.mixed=false;saved.mixes={}}
    check(typeof saved.mixed==='boolean'&&!(saved.today&&saved.mixed)&&Object.getPrototypeOf(saved.mixes)===Object.prototype)
    if(saved.focus===undefined){saved.focus=0;saved.drills={}}
    check([0,2,3,4].includes(saved.focus)&&!(saved.focus&&(saved.mixed||saved.today)))
    check(Object.getPrototypeOf(saved.drills)===Object.prototype)
    for(const [key,r] of Object.entries(saved.drills)){
      check(/^[234]@(10|20|100)$/.test(key))
      const [t,limit]=key.split('@').map(Number)
      if(t===4){
        if(limit>10)check(saved.groups[2].wide[limit]&&saved.groups[3].wide[limit])
        validate(r,id=>dailyFact(id,limit)&&/^[23]\|/.test(id))
        if(r.plan.length){
          check(balanced(r.plan))
          counters({...r.run,n:r.slot})
          for(const id of r.plan.slice(0,r.slot))check(saved.groups[id[0]].stats[id.slice(2)])
        }
        if(r.best!==undefined)check(nat(r.best)&&r.best>0&&r.best<=30000)
        if(r.lastRun){
          const {solo,timed,avg,eligible,record,length=10}=r.lastRun
          check(sizes.includes(length)&&nat(solo)&&solo<=length&&nat(timed)&&timed<=solo&&(timed?nat(avg)&&avg<=30000:avg===null))
          check(typeof record==='boolean'&&eligible===(solo>=Math.ceil(length*.9)&&timed===solo))
        }
        continue
      }
      if(limit>10)check(saved.groups[t].wide[limit])
      validate(r,id=>{
        const q=dailyFact(id,limit)
        return q?.t===t&&crossing(q)
      })
      for(const id of r.plan.slice(0,r.slot))check(saved.groups[t].stats[id.slice(2)])
    }
    for(const [key,r] of Object.entries(saved.mixes)){
      check(ranges.includes(+key)&&String(+key)===key)
      if(+key>10)check(saved.groups[2].wide[key]&&saved.groups[3].wide[key])
      validate(r,id=>dailyFact(id,+key)&&/^[23]\|/.test(id))
      if(r.plan.length)check(balanced(r.plan))
      for(const id of r.plan.slice(0,r.slot))check(saved.groups[id[0]].stats[id.slice(2)])
    }
    check(Array.isArray(saved.recent)&&saved.recent.length<=2&&saved.recent.every(key=>dailyFact(key,100)))
    if(saved.daily){
      const d=saved.daily
      check(nat(d.day)&&ranges.includes(d.limit)&&d.round<=3&&(d.round<3||d.plan.length===0))
      validate(d,id=>dailyFact(id,d.limit))
    }
    saved.groups.forEach((g,t)=>{
      check([g.count,g.dailyN,g.dailyCount].every(nat)&&Object.getPrototypeOf(g.wide)===Object.prototype)
      check(Object.getPrototypeOf(g.stats)===Object.prototype)
      if(width(t,saved.range)>10)check(g.wide[saved.range])
      if(saved.daily?.plan.length&&width(t,saved.daily.limit)>10)check(g.wide[saved.daily.limit])
      const base=g.rewardBase===undefined?0:g.rewardBase
      check(nat(base)&&nat(g.legacy)&&g.legacy*6<=g.count-base&&(!g.legacy||t===2||t===3))
      // Freeze the old automatic exchanges once, before adding any new rewards.
      const limit=Math.floor((g.count-base-g.legacy*6)/treasures[t].cost)
      if(g.redeemed===undefined)g.redeemed=limit
      check(nat(g.redeemed)&&g.redeemed<=limit)
      let rounds=0,total=0
      for(const [key,r] of [['10',g],...Object.entries(g.wide)]){
        check(key==='10'||(['20','100'].includes(key)&&width(t,100)>10))
        const arithmetic=t===2||t===3
        check(r.long===undefined||arithmetic&&nat(r.long)&&r.long<=r.round)
        check(r.blocks===undefined||nat(r.blocks)&&r.blocks<=r.round*19)
        validate(r,id=>lookup(t,id,+key))
        check(r.plan.slice(0,r.slot).every(id=>g.stats[id]))
        rounds+=r.round
      }
      check(g.count-g.dailyCount>=2*rounds&&g.count-g.dailyCount<=3*rounds)
      for(const [id,v] of Object.entries(g.stats)){
        counters(v)
        check(lookup(t,id)&&[v.level,v.index,v.due,v.last].every(nat)&&v.last<=8640000000000000&&
          v.level<=3&&v.n>0&&['','help','slow'].includes(v.weak))
        check([v.fastDay,v.recheck].every(x=>x===undefined||nat(x)))
        check([v.automatic,v.mastered].every(x=>x===undefined||typeof x==='boolean'))
        total+=v.n
      }
      check(total===played(g))
    })
    if(saved.battles!==undefined){
      check(Array.isArray(saved.battles)&&saved.battles.length<=30)
      check(new Set(saved.battles.map(b=>b.id)).size===saved.battles.length)
      for(const b of saved.battles){
        check(typeof b.id==='string'&&/^[a-f0-9]{32}$/.test(b.id)&&typeof b.win==='boolean'&&
          [b.skill,b.which,b.team,b.correct,b.played,b.total,b.ms,b.at].every(nat)&&
          b.skill<=5&&b.which<9&&b.team<5&&ranges.includes(b.range)&&Number.isSafeInteger(b.delta)&&
          b.correct<=b.played&&b.played<=b.total&&b.total>=30&&b.total<=200)
      }
      s.battles=saved.battles
    }
    for(const key of ['t','range','length','goals','today','daily','mixed','mixes','focus','drills','days','groups','recent'])s[key]=saved[key]
    return s
  }
  return {recordBattle,sizes,goal,goalKey,types,treasures,redeem,stock,clearRewards,decks,deck,lookup,fresh,current,single,question,answerLimit,transition,encode,decode,day,newDay,slowMs,fastMs,stage,stages,crossing,bridge}
})()
