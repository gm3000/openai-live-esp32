import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'

// Load the same classic script the paired site and the file:// preview use.
const source=readFileSync(new URL('public/math/trainer.js',import.meta.url),'utf8')
const T=runInNewContext(source+'\nTrainer')
const start=new Date(2026,11,24,12).getTime()
const shortSet=()=>({...T.fresh(),length:5})
const pick=(state=shortSet(),t=2,now=start)=>T.transition(state,'pick'+t,null,now)
const solve=(s,ms=1200,now=start)=>T.transition(s,String(T.question(s).answer),ms,now)
const resume=s=>pick(T.decode(T.encode(s)),s.t)
function finish(s,ms=1000,now=start){
  while(s.tab==='play')s=solve(s,ms,now)
  return s
}

test('five complete 10以内 decks, opening exercise and independent keys',()=>{
  assert.deepEqual(Array.from(T.decks,d=>d.size),[10,45,100,55,9])
  T.decks.forEach((deck,t)=>{
    for(const {a,b,answer} of deck.values()){
      assert.ok(answer>=0&&answer<=(t===2?20:10))
      assert.equal([a===answer,b+answer===a,a+b===answer,a-b===answer,a+answer===10][t],true)
    }
  })
  let s=pick()
  const answers=[]
  while(s.tab==='play'){answers.push(T.question(s).answer);s=solve(s)}
  assert.deepEqual(answers,[5,6,8,13,20])
  assert.equal(s.reward,3)
  assert.equal(T.decode(T.encode(s)).tab,'intro')
  assert.equal(s.groups[2].count,3)
  assert.equal(Object.keys(s.groups[2].stats).length,5)
})

test('a retry stays one completed attempt and is scheduled again, with a single recovery bonus',()=>{
  let s=pick()
  s=T.transition(s,'4')
  s=resume(T.transition(s,'0'))
  assert.equal(s.groups[2].help,true)
  assert.equal(s.groups[2].slot,0)
  assert.deepEqual(Object.keys(s.groups[2].stats),[])
  s=solve(s)
  s=solve(T.transition(s,'hint'))
  s=solve(s,5300)
  s=finish(s)
  const {stats}=s.groups[2]
  assert.equal(stats['2.3'].n,1)
  assert.equal(stats['2.3'].solo,0)
  assert.equal(stats['4.2'].timed,0)
  assert.equal(stats['3.5'].weak,'slow')
  assert.equal(stats['3.5'].solo,1)
  assert.equal(s.groups[2].band,0)
  s=pick(s)
  assert.ok(s.groups[2].plan.includes('2.3')&&s.groups[2].plan.includes('4.2'))
  assert.ok(!s.groups[2].plan.includes('3.5'))
  s=finish(s)
  assert.equal(s.reward,3)
  assert.equal(s.groups[2].count,5)
  assert.equal(s.groups[2].stats['2.3'].n,2)
  assert.equal(s.groups[2].stats['2.3'].solo,1)
  assert.ok(pick(s).groups[2].plan.includes('3.5'))
})

test('difficulty reacts to independent responses, with spacing by round or calendar',()=>{
  const strong=finish(pick())
  const assisted=finish(pick(),5500)
  assert.equal(strong.groups[2].band,2)
  assert.equal(assisted.groups[2].band,0)
  assert.equal(strong.groups[2].stats['2.3'].due,2)
  assert.ok(!pick(strong).groups[2].plan.includes('2.3'))
  assert.ok(pick(strong,2,start+2*86400000).groups[2].plan.includes('2.3'))
  let s=strong
  for(let i=0;i<28;i++)s=finish(pick(s))
  const record=s.groups[2].stats['2.3']
  assert.equal(record.level,3)
  assert.equal(record.due-Math.floor((record.index-1)/5),8)
})

test('interrupted questions never inflate reaction times or duplicate counts',()=>{
  let s=solve(pick(),null)
  s=solve(s,35000)
  s=resume(s)
  assert.equal(s.groups[2].slot,2)
  const d=s.days[T.day(start)]
  assert.equal(d.timed,0)
  assert.equal(d.solo,2)
  assert.ok(Object.values(s.groups[2].stats).every(r=>!r.level&&!r.weak))
  s=solve(s,900)
  assert.equal(s.days[T.day(start)].timed,1)
  assert.equal(s.days[T.day(start)].ms,900)
  const q=T.question(s)
  s=solve(pick(s,1))
  s=pick(T.decode(T.encode(s)))
  assert.equal(T.question(s).id,q.id)
  assert.equal(s.groups[1].slot,1)
  assert.equal(s.groups[2].slot,3)
})

test('uncertain timing neither grants mastery nor penalizes a known fact',()=>{
  let s=pick()
  // Exercise a previously scored fact regardless of how many new facts remain.
  for(let i=0;i<15&&!s.groups[2].stats[T.question(s).id];i++){
    s=solve(s)
    if(s.tab==='end')s=pick(s)
  }
  const id=T.question(s).id
  const before=s.groups[2].stats[id]
  assert.ok(before.level>0)
  const after=solve(s,null).groups[2].stats[id]
  assert.equal(after.level,before.level)
  assert.equal(after.timed,before.timed)
  assert.equal(after.solo,before.solo+1)
  assert.equal(after.weak,'')
})

test('long-run coverage, no duplicate plan or immediate repeats, bounded local data',()=>{
  for(let t=0;t<5;t++){
    let s=shortSet()
    const visited=new Set(),recent=[]
    for(let r=0;r<36;r++){
      const now=start+r*86400000
      s=pick(T.decode(T.encode(s)),t,now)
      assert.equal(new Set(s.groups[t].plan).size,5)
      for(let i=0;i<5;i++){
        const id=T.question(s).id
        assert.ok(!recent.includes(id))
        recent.push(id)
        if(recent.length>2)recent.shift()
        visited.add(id)
        if((r+i)%7===0)s=T.transition(s,'hint')
        s=solve(s,(r+i)%9===0?6000:900,now)
      }
      assert.equal(s.tab,'end')
    }
    assert.equal(visited.size,T.decks[t].size)
    assert.equal(Object.keys(s.days).length,7)
    assert.ok(Object.values(s.days).every(d=>d.n===5))
    assert.ok(!T.encode(s).includes('reward'))
  }
})

test('invalid storage cannot choose a question outside its deck or inject report text',()=>{
  const snapshot=JSON.parse(T.encode(solve(pick())))
  for(const change of [
    s=>s.groups[2].plan[1]='8.11',
    s=>s.groups[2].plan[1]='11.8',
    s=>s.groups[2].plan.fill('2.3'),
    s=>s.groups[2].stats['2.3'].n='1',
    s=>s.groups[2].stats['2.3'].last='html',
    s=>s.t=-1,
    s=>s.days={'<html>':{}}
  ]){
    const data=structuredClone(snapshot)
    change(data)
    assert.throws(()=>T.decode(JSON.stringify(data)))
  }
})

const daily=(s,now=start)=>T.transition(s,'daily',null,now)
const range=(s,n)=>T.transition(s,'range'+n,null,start)
const home=s=>T.transition(s,'back',null,start)
const load=s=>T.decode(T.encode(s))
test('ranges cap both operands independently and keep subtraction non-negative',()=>{
  for(const limit of [10,20,100]){
    for(let t=0;t<5;t++){
      const all=T.deck(t,limit)
      assert.equal(all.size,[10,limit*(limit-1)/2,limit**2,limit*(limit+1)/2,9][t])
      for(const q of all.values()){
        assert.ok(Math.max(q.a,q.b)<=limit&&q.answer>=0&&q.answer<=(t===2?2*limit:limit))
        assert.deepEqual(T.lookup(t,q.id,limit),q)
        if(Math.max(q.a,q.b)>10)assert.equal(T.lookup(t,q.id,10),undefined)
        assert.equal([q.a===q.answer,q.b+q.answer===q.a,q.a+q.b===q.answer,q.a-q.b===q.answer,q.a+q.answer===10][t],true)
      }
    }
    assert.equal(T.lookup(2,limit+'.'+limit,limit).answer,2*limit)
    assert.equal(T.lookup(3,limit+'.'+limit,limit).answer,0)
    assert.equal(T.lookup(3,'1.'+limit,limit),undefined)
    assert.equal(T.lookup(2,'8.5',limit).answer,13)
  }
})

test('a legacy in-progress set resumes unchanged, then new sums cross the operand limit',()=>{
  const s=solve(pick())
  const old=['2.3','4.2','3.5','1.6','5.4']
  T.current(s).plan=old
  const paused=resume(s)
  assert.deepEqual(Array.from(T.current(paused).plan),old)
  assert.equal(T.question(paused).id,'4.2')
  const next=pick(finish(paused,5200))
  assert.ok(T.current(next).plan.some(id=>T.lookup(2,id,10).answer>10))
  assert.equal(next.groups[2].stats['2.3'].n,1)
})

test('maximum sums survive reload and score in each range without accepting larger numbers',()=>{
  for(const n of [10,20,100]){
    let s=pick(range(shortSet(),n))
    const id=n+'.'+n
    const plan=T.current(s).plan
    T.current(s).plan=[id,...plan.filter(x=>x!==id).slice(0,4)]
    s=resume(s)
    assert.equal(T.answerLimit(s),2*n)
    assert.equal(T.question(s).answer,2*n)
    assert.equal(T.encode(T.transition(s,String(2*n+1))),T.encode(s))
    s=load(solve(s))
    assert.equal(s.groups[2].stats[id].solo,1)
    assert.equal(T.current(s).slot,1)
  }
})

test('real 17.2 snapshot shape keeps a paused round, stats, help and teammates after upgrades',()=>{
  let s=solve(pick(finish(pick())))
  s=T.transition(s,'hint')
  const legacy={t:2,days:s.days,groups:s.groups.map(({count,round,plan,slot,bonus,help,stats,band})=>
    ({count,round,plan,slot,bonus,help,stats,band}))}
  legacy.groups[2].count=2
  s=T.decode(JSON.stringify(legacy))
  const original=T.question(pick(s))
  assert.equal(T.single(s).help,true)
  assert.equal(T.single(s).count,2)
  assert.equal(T.single(s).slot,1)
  for(const limit of [20,100]){
    s=home(solve(pick(range(s,limit))))
    assert.equal(T.single(s).slot,1)
  }
  const copy=load(s)
  assert.equal(T.question(pick(range(copy,20))).answer,16)
  assert.equal(T.question(pick(range(copy,100))).answer,55)
  s=pick(range(copy,10))
  assert.equal(T.question(s).id,original.id)
  assert.equal(T.single(s).help,true)
  assert.equal(T.single(s).count,2)
  assert.equal(T.single(s).stats['2.3'].n,1)
})

test('daily sets preserve independent practice, revisit misses and do not double-award',()=>{
  for(const limit of [10,20,100]){
    let s=range(shortSet(),limit)
    s=home(solve(pick(s)))
    const pause=T.question(pick(s))
    const encountered=new Set()
    let missed
    for(let set=0;set<3;set++){
      s=daily(load(s))
      assert.equal(s.daily.round,set)
      assert.equal(new Set(s.daily.plan).size,5)
      if(set===2)assert.ok(s.daily.plan.includes(missed))
      for(let i=0;i<5;i++){
        const q=T.question(s)
        assert.ok(q.answer>=0&&q.answer<=T.answerLimit(s)&&Math.max(q.a,q.b)<=limit)
        assert.equal(T.answerLimit(s),[10,limit,2*limit,limit,10][q.t])
        encountered.add(q.t)
        if(!i&&!set){
          missed=s.daily.plan[i]
          s=T.transition(s,'hint')
        }
        if(i===1){
          s=daily(load(home(s)))
          assert.equal(T.question(s).id,q.id)
          assert.equal(s.daily.slot,1)
        }
        s=solve(s)
      }
      assert.equal(s.tab,'end')
      assert.equal(s.reward,set===0?2:3)
      s=home(s)
    }
    assert.equal(encountered.size,5)
    assert.equal(s.groups.reduce((n,g)=>n+g.count,0),8)
    assert.equal(T.encode(daily(s)),T.encode(s))
    assert.equal(T.question(pick(s)).id,pause.id)
    assert.equal(T.single(s).slot,1)
    assert.equal(s.days[T.day(start)].n,16)
    const tomorrow=daily(load(s),start+86400000)
    assert.equal(tomorrow.daily.round,0)
    assert.equal(tomorrow.daily.slot,0)
    assert.equal(tomorrow.groups.reduce((n,g)=>n+g.count,0),8)
  }
})

test('streak praise, help and breakthrough grant at most one extra companion',()=>{
  let s=pick()
  s=solve(solve(solve(s)))
  assert.equal(s.effect,'streak')
  s=solve(solve(s))
  assert.equal(s.effect,'perfect')
  assert.equal(s.reward,3)
  const other=finish(T.transition(pick(),'hint'))
  assert.equal(other.reward,2)
  let review=pick(other),bonus=0
  while(review.tab==='play'){
    review=solve(review)
    if(review.effect==='breakthrough')bonus++
  }
  assert.equal(bonus,1)
  assert.equal(review.reward,3)
  assert.equal(review.groups[2].count,5)
})

test('switching ranges during a daily break keeps the active limit until the next set',()=>{
  let s=daily(range(shortSet(),100))
  s=solve(s)
  const q=T.question(s)
  s=range(home(s),10)
  s=daily(load(s))
  assert.equal(s.daily.limit,100)
  assert.equal(T.question(s).id,q.id)
  s=daily(load(home(finish(s))))
  assert.equal(s.daily.limit,10)
  assert.ok(s.daily.plan.every(id=>T.lookup(+id[0],id.slice(2),10)))
  const broken=JSON.parse(T.encode(s))
  broken.daily.plan[0]='2|98.2'
  assert.throws(()=>T.decode(JSON.stringify(broken)))
})

const mixed=s=>T.transition(s,'mixed',null,start)
test('mixed sets alternate the extra sign, reuse stats and leave daily and solo slots alone',()=>{
  let s=home(solve(daily(home(solve(pick())))))
  const first=s.daily.plan.slice(),solo=s.groups[2].plan.slice()
  for(const limit of [10,20,100]){
    s=range(s,limit)
    for(let i=0;i<4;i++){
      s=mixed(load(s))
      const keys=T.current(s).plan
      assert.equal(keys.filter(key=>key.startsWith('2|')).length,i%2?2:3)
      assert.equal(new Set(keys).size,5)
      const before=s.groups[2+i%2].count
      for(let j=0;j<5;j++){
        const q=T.question(s)
        assert.ok([2,3].includes(q.t)&&Math.max(q.a,q.b)<=limit&&q.answer>=0)
        if(j===1){
          s=mixed(load(home(T.transition(s,'hint'))))
          assert.equal(T.question(s).id,q.id)
          assert.ok(T.current(s).help)
        }
        const n=s.groups[q.t].stats[q.id]?.n||0
        s=solve(s)
        assert.equal(s.groups[q.t].stats[q.id].n,n+1)
      }
      assert.equal(s.tab,'end')
      assert.equal(s.groups[2+i%2].count,before+s.reward)
      s=home(load(s))
    }
  }
  assert.deepEqual(s.groups[2].plan,solo)
  assert.deepEqual(s.daily.plan,first)
  assert.equal(s.groups[2].slot,1)
  assert.equal(s.daily.slot,1)
  assert.equal(s.days[T.day(start)].n,62)
})
test('mixed ranges pause independently, upgrade old saves and reject invalid plans',()=>{
  const old=JSON.parse(T.encode(home(solve(pick()))))
  delete old.mixes
  delete old.mixed
  let s=home(solve(mixed(T.decode(JSON.stringify(old)))))
  const q=T.question(mixed(s))
  s=home(solve(mixed(range(s,20))))
  s=mixed(range(load(s),10))
  assert.deepEqual(T.question(s),q)
  assert.equal(T.current(pick(s)).slot,1)
  for(const bad of ['0|3.0','2|11.1','3|2.8']){
    const snap=JSON.parse(T.encode(s))
    snap.mixes[10].plan[1]=bad
    assert.throws(()=>T.decode(JSON.stringify(snap)))
  }
})

const drill=(s,t,now=start)=>T.transition(s,'focus'+t,null,now)
test('special practice covers carry and borrow, including 10 and 100, with independent resume',()=>{
  const snapshot=JSON.parse(T.encode(home(solve(pick()))))
  delete snapshot.focus
  delete snapshot.drills
  let s=T.decode(JSON.stringify(snapshot))
  for(const limit of [10,20,100]){
    s=range(s,limit)
    for(const t of [2,3]){
      for(let set=0;set<4;set++){
        s=drill(s,t)
        const r=T.current(s)
        assert.equal(r.round,set)
        assert.equal(new Set(r.plan).size,5)
        for(let j=0;j<5;j++){
          const q=T.question(s)
          assert.ok(q.t===t&&q.a<=limit&&q.b<=limit&&q.answer>=0)
          assert.equal(T.crossing(q),true)
          if(j===2){
            s=drill(load(home(s)),t)
            assert.equal(T.question(s).id,q.id)
          }
          s=solve(s)
        }
        assert.equal(s.earnedBy,t)
        s=home(load(s))
      }
    }
  }
  assert.equal(s.groups[2].slot,1)
  assert.equal(s.days[T.day(start)].n,121)
  assert.equal(T.crossing(T.lookup(2,'60.40')),true)
  assert.equal(T.crossing(T.lookup(3,'100.20')),true)
  assert.equal(T.crossing(T.lookup(3,'20.10')),false)
  const invalid=JSON.parse(T.encode(drill(s,3)))
  invalid.drills['3@100'].plan[0]='3|20.10'
  assert.throws(()=>T.decode(JSON.stringify(invalid)))
})

test('bridge hints regroup into equal expressions without negative intermediate quantities',()=>{
  for(const t of [2,3])for(const q of T.deck(t,100).values()){
    const split=T.bridge(q)
    if(!split)continue
    const {a,b,answer}=q
    if(split.borrow){
      assert.equal(split.base+(10-b),answer)
      assert.ok(b<10&&split.base>=0)
    }else{
      assert.ok(split.first>0&&split.rest>=0)
      assert.equal(split.first+split.rest,b)
      assert.equal((a+(t===2?1:-1)*split.first)%10,0)
    }
  }
  const q=T.lookup(2,'8.5')
  assert.deepEqual({...T.bridge(q)},{first:2,rest:3})
  assert.deepEqual({...T.bridge(T.lookup(3,'13.8'))},{first:3,rest:5})
})

test('mastery requires independent answers, automaticity requires speed across days',()=>{
  let s=shortSet()
  function attempt(ms,now,help=false){
    s=pick(home(s),2,now)
    T.current(s).plan=['8.5','2.3','4.2','7.6','10.10']
    T.current(s).slot=0
    if(help)s=T.transition(s,'hint')
    s=solve(s,ms,now)
    const v=s.groups[2].stats['8.5']
    s=finish(s,1300,now)
    s=load(s)
    return v
  }
  assert.equal(T.stage(attempt(1100,start)),0)
  assert.equal(T.stage(attempt(1100,start)),1)
  assert.equal(T.stage(attempt(1100,start)),2)
  assert.equal(T.stage(attempt(null,start)),2)
  const next=start+86400000
  const quick=attempt(1200,next)
  assert.equal(T.stage(quick),3)
  assert.equal(quick.due-Math.floor((quick.index-1)/5),16)
  assert.equal(T.stage(attempt(5100,next)),0)
  assert.equal(T.stage(attempt(1100,next,true)),0)
})
test('tomorrow revisits a recovered addition with the operands swapped',()=>{
  let s=pick()
  s=finish(T.transition(s,'hint'))
  s=finish(pick(s))
  const next=start+86400000
  assert.equal(s.groups[2].stats['2.3'].recheck,T.day(next))
  s=home(finish(daily(home(load(s)),next),1300,next))
  s=daily(load(s),next)
  assert.ok(s.daily.plan.includes('2|3.2'))
})
test('first mastery gives one bonus even with a later hint, without repeat farming',()=>{
  let s=home(finish(pick()))
  for(const reward of [3,2]){
    s=pick(s)
    T.current(s).plan=reward===3?['2.3','1.6','8.2','4.4','7.7']:['2.3','1.6','9.1','3.4','2.7']
    s=solve(s)
    assert.equal(T.current(s).bonus,reward===3)
    s=home(finish(T.transition(s,'hint')))
    assert.equal(s.groups[2].count,reward===3?6:8)
  }
})

test('only explicit trades spend partners, even across multiple thresholds and reloads',()=>{
  for(const [t,cost] of [12,9,15,15,9].entries()){
    let s=shortSet()
    for(let i=0;i<9;i++)s=home(finish(pick(s,t)))
    for(let i=0;i<3;i++)s=load(s)
    const max=Math.floor(27/cost)
    assert.deepEqual({...T.stock(t,s.groups[t])},{buddies:27,items:0})
    for(const n of [-1,0,1.5,'1',max+1])assert.equal(T.redeem(s,t,n),null)
    const traded=load(T.redeem(s,t,max))
    assert.equal(traded.groups[t].count,27)
    assert.deepEqual({...T.stock(t,traded.groups[t])},{buddies:27%cost,items:max})
    assert.equal(T.redeem(traded,t,1),null)
    assert.equal(s.groups[t].redeemed,0)
    const old=JSON.parse(T.encode(s))
    for(const g of old.groups)delete g.redeemed
    const migrated=T.decode(JSON.stringify(old))
    assert.deepEqual({...T.stock(t,migrated.groups[t])},{buddies:27%cost,items:max})
    assert.equal(T.encode(migrated),T.encode(load(migrated)))
    for(const n of [-1,null,1.5,max+1]){
      old.groups[t].redeemed=n
      assert.throws(()=>T.decode(JSON.stringify(old)))
    }
  }
})

test('existing treasure and a five-question pause survive the switch to fifteen',()=>{
  let s=shortSet()
  for(let i=0;i<5;i++){
    const next=pick(s)
    s=home(finish(i?next:T.transition(next,'hint')))
  }
  const snapshot=JSON.parse(T.encode(home(solve(pick(s)))))
  delete snapshot.length
  for(const g of snapshot.groups)delete g.legacy
  s=T.decode(JSON.stringify(snapshot))
  assert.equal(s.length,10)
  assert.equal(s.groups[2].legacy,2)
  assert.deepEqual({...T.stock(2,load(T.clearRewards(s)).groups[2])},{buddies:0,items:0})
  assert.deepEqual({...T.stock(2,s.groups[2])},{items:2,buddies:2})
  s=pick(load(s))
  assert.equal(T.current(s).plan.length,5)
  assert.equal(T.current(s).slot,1)
  s=home(finish(s))
  for(let i=0;i<4;i++)s=load(home(finish(pick(s))))
  const g=s.groups[2]
  assert.equal(g.count,29)
  assert.deepEqual({...T.stock(2,g)},{items:2,buddies:17})
  assert.deepEqual({...T.stock(2,T.redeem(s,2,1).groups[2])},{items:3,buddies:2})
})
test('new arithmetic and mixed sets have ten questions, reload midway and retain counts',()=>{
  for(const limit of [10,20,100]){
    for(const mode of ['pick2','pick3','mixed','focus4']){
      let s=range(T.fresh(),limit)
      const begin=s=>T.transition(s,mode,null,start)
      for(let i=0;i<3;i++){
        s=begin(s)
        const keys=T.current(s).plan
        assert.equal(new Set(keys).size,10)
        if(mode==='mixed'||mode==='focus4')assert.equal(keys.filter(k=>k.startsWith('2|')).length,5)
        for(let j=0;j<10;j++){
          if(j===6)s=begin(load(home(s)))
          assert.equal(T.current(s).slot,j)
          assert.ok(Math.max(T.question(s).a,T.question(s).b)<=limit)
          s=solve(s)
        }
        assert.equal(s.tab,'end')
        s=load(home(s))
      }
      assert.equal(s.days[T.day(start)].n,30)
    }
  }
})
test('speed best needs nine independent answers and trustworthy timings, bonus only for a new best',()=>{
  let s=T.fresh()
  function attempt(ms,misses,skip=false){
    s=drill(s,4)
    for(let j=0;j<10;j++){
      if(j<misses)s=T.transition(s,'hint')
      s=solve(s,skip&&j===9?null:ms)
    }
    const r=T.current(s),reward=s.reward
    s=load(home(s))
    return {best:r.best,bonus:r.lastRun.record,reward}
  }
  assert.equal(attempt(800,2).best,undefined)
  assert.equal(attempt(1200,1).best,1200)
  assert.equal(attempt(700,0,true).best,1200)
  assert.equal(attempt(1200,0).bonus,false)
  assert.deepEqual(attempt(900,0),{best:900,bonus:true,reward:4})
  assert.equal(attempt(300,2).best,900)
  s=range(s,20)
  assert.equal(attempt(1800,0).best,1800)
  assert.equal(s.drills['4@10'].best,900)
})
test('reward reset keeps speed scores, learning and unfinished sets; new rewards start at zero',()=>{
 let s=home(finish(drill(T.fresh(),4)))
 for(let i=0;i<5;i++)s=home(finish(pick(s)))
 s=home(solve(pick(s,3)))
 const expected=JSON.parse(T.encode(s))
 const cleared=load(T.clearRewards(s))
 for(const [i,g] of cleared.groups.entries()){
   assert.deepEqual({...T.stock(i,g)},{buddies:0,items:0})
   expected.groups[i].rewardBase=g.count
 }
 assert.deepEqual(JSON.parse(T.encode(cleared)),expected)
 assert.equal(T.current(resume(cleared)).slot,1)
 const next=finish(pick(cleared))
 assert.deepEqual({...T.stock(2,load(next).groups[2])},{buddies:next.reward,items:0})
 expected.groups[2].rewardBase++
 assert.throws(()=>T.decode(JSON.stringify(expected)))
})

const F=runInNewContext(source+'\n'+readFileSync(new URL('public/math/progress.js',import.meta.url),'utf8')+'\nFamilyMath')
const attempts=s=>s.groups.reduce((n,g)=>n+Object.values(g.stats).reduce((a,v)=>a+v.n,0),0)
test('concurrent trades cannot spend the same balance or undo a remote reset',()=>{
 let s=shortSet()
 for(let i=0;i<6;i++)s=home(finish(pick(s)))
 const base=T.encode(s), traded=T.encode(T.redeem(s,2,1))
 const stock=raw=>({...T.stock(2,T.decode(raw).groups[2])})
 assert.deepEqual(stock(F.merge(traded,traded,base)),{buddies:3,items:1})
 assert.deepEqual(stock(F.merge(T.encode(T.clearRewards(s)),traded,base)),{buddies:0,items:0})
 assert.deepEqual(stock(F.merge(traded,base)),{buddies:21,items:1})
 const answers=D.questions(s,2,100).map(q=>({q,ok:true,ms:500}))
 const prize=D.settle(s,{id:'d'.repeat(32),team:2,skill:2,which:5,answers,range:10})
 assert.deepEqual(stock(T.encode(prize)),{buddies:18,items:1})
 assert.deepEqual(stock(F.merge(traded,T.encode(prize),base)),{buddies:3,items:2})
})
test('family import adds independent history, speed minima, and unfinished practice without resurrecting reset rewards',()=>{
 const a=home(finish(drill(T.fresh(),4),900))
 const b=home(finish(drill(T.fresh(),4),1400,start+10000))
 const first=home(solve(pick(a,3)))
 const second=home(solve(solve(pick(b,3))))
 const combined=T.decode(F.merge(T.encode(T.clearRewards(first)),T.encode(second)))
 assert.equal(attempts(combined),23)
 assert.equal(combined.drills['4@10'].best,900)
 assert.equal(combined.drills['4@10'].lastRun.avg,1400)
 assert.equal(combined.groups[3].slot,2)
 assert.equal(Object.values(combined.days)[0].n,23)
 combined.groups.forEach((g,i)=>assert.deepEqual({...T.stock(i,g)},{...T.stock(i,second.groups[i])}))
})
test('concurrent changes count the common prefix only once and retain a remote reset',()=>{
 const base=home(finish(pick()))
 const a=home(finish(pick(T.clearRewards(base))))
 const b=home(finish(drill(base,4)))
 const joined=T.decode(F.merge(T.encode(a),T.encode(b),T.encode(base)))
 assert.equal(attempts(joined),20)
 assert.equal(joined.groups[2].rewardBase,3)
 assert.equal(joined.drills['4@10'].best,1000)
 assert.equal(Object.values(joined.days)[0].n,20)
})
test('imports preserve mixed modes, wide ranges, daily and all five groups',()=>{
 let a=shortSet(), b=T.fresh()
 for(const limit of [10,20,100]){
   a=range(a,limit)
   b=range(b,limit)
   for(let t=0;t<5;t++){
     a=home(finish(pick(a,t)))
     b=home(solve(pick(b,t)))
   }
   a=home(finish(drill(a,4)))
   b=home(finish(drill(b,4),750))
   b=home(finish(T.transition(b,'mixed',null,start)))
 }
 a=home(finish(daily(a)))
 const c=T.decode(F.merge(T.encode(a),T.encode(b)))
 assert.equal(attempts(c),attempts(a)+attempts(b))
 for(const limit of [10,20,100])assert.equal(c.drills['4@'+limit].best,750)
})

test('each skill independently saves a target and supports longer rounds including small decks',()=>{
 let s=T.fresh()
 for(const [idx,mode] of ['pick0','pick1','pick2','pick3','pick4','daily','mixed','focus2','focus3','focus4'].entries()){
   const size=idx===4?100:idx%2?15:20
   s.goals={...s.goals,[mode]:{size,seconds:60+idx}}
   s=T.transition(load(s),mode,null,start)
   assert.equal(T.goal(s).seconds,60+idx,mode)
   assert.equal(T.current(s).plan.length,size,mode)
   for(let i=0;i<size;i++){
     if(i===8){
       T.current(s).usedMs=7654
       s=T.transition(load(home(s)),mode,null,start)
       assert.equal(T.current(s).usedMs,7654)
     }
     s=solve(s)
   }
   assert.equal(s.tab,'end')
   assert.equal(T.current(s).usedMs,undefined)
   s=load(home(s))
 }
 assert.equal(s.drills['4@10'].lastRun.length,15)
 assert.equal(s.drills['4@10'].best,1200)
 assert.equal(s.goals.pick4.size,100)
 assert.equal(s.goals.pick0.seconds,60)
 assert.equal(attempts(s),255)
})
test('speed settings keep original best, eligibility scales with size',()=>{
 let s=home(finish(drill(T.fresh(),4),900))
 s.goals={focus4:{size:20,seconds:45}}
 for(const misses of [3,2]){
   s=drill(load(s),4)
   for(let i=0;i<20;i++)s=solve(i<misses?T.transition(s,'hint'):s,700)
   assert.equal(T.current(s).best,misses===2?700:900)
   s=home(s)
 }
 const bad=JSON.parse(T.encode(s))
 bad.goals.focus4.seconds=-1
 assert.throws(()=>T.decode(JSON.stringify(bad)))
})

const D=runInNewContext(source+'\n'+readFileSync(new URL('public/math/duel.js',import.meta.url),'utf8')+'\nDuel')
test('nine opponents, six skills, bounds, long cycles and correct pass boundaries',()=>{
 assert.equal(D.foes.length,9)
 for(const [which,f] of D.foes.entries()){
   assert.ok(f.n>=30&&f.n<=200&&f.limit>=1&&f.limit<=5&&f.rate>=90&&f.rate<=100)
   for(let skill=0;skill<6;skill++){
     const s=home(solve(pick()))
     const qs=D.questions(s,skill,f.n)
     assert.ok(qs.every((q,i)=>q!==qs[i-1]&&(skill===5?[2,3].includes(q.t):q.t===skill)))
     const answers=qs.map((q,i)=>({q,ok:i<f.need,ms:500}))
     const team=skill===5?2:skill
     const game={id:'a'.repeat(32),skill,which,team,answers,range:10}
     const won=load(D.settle(s,game))
     assert.equal(won.battles[0].win,true)
     assert.equal(won.groups[2].slot,1)
     assert.equal(attempts(won),1+f.n)
     assert.equal(D.settle(won,game),won)
     assert.equal(won.groups[team].count,f.gift||T.treasures[team].cost)
     answers[f.need-1].ok=false
     const lost=load(D.settle(won,{...game,id:'b'.repeat(32)}))
     assert.equal(lost.battles[0].win,false)
     assert.equal(T.stock(team,lost.groups[team]).items,T.stock(team,won.groups[team]).items)
     assert.equal(T.stock(team,lost.groups[team]).buddies,Math.max(0,f.gift-f.loss))
   }
 }
})
test('full timeout records only presented questions and does not change speed records',()=>{
 const s=home(finish(drill(T.fresh(),4)))
 const answers=D.questions(s,5,27).map(q=>({q,ms:5000,ok:false}))
 const r=D.settle(s,{id:'c'.repeat(32),skill:5,team:2,range:10,which:1,answers})
 assert.equal(attempts(r),37)
 assert.equal(r.battles[0].win,false)
 assert.equal(r.drills['4@10'].best,s.drills['4@10'].best)
 assert.equal(load(T.clearRewards(r)).battles.length,1)
})
test('concurrent battle losses spend only remaining partners, keeping historical treasure',()=>{
 let base=home(finish(pick()))
 base=home(finish(pick(base)))
 base=home(finish(pick(base)))
 base.groups[2].legacy=1
 assert.equal(T.stock(2,base.groups[2]).buddies,3)
 const answers=D.questions(base,2,60).map(q=>({q,ok:false,ms:500}))
 const loss=id=>T.encode(D.settle(base,{id:id.repeat(32),team:2,skill:2,which:2,answers,range:10}))
 const a=loss('e'),b=loss('f')
 const merged=T.decode(F.merge(a,b,T.encode(base)))
 assert.equal(merged.battles.length,2)
 assert.deepEqual({...T.stock(2,merged.groups[2])},{buddies:1,items:1})
 const next=home(finish(pick(merged)))
 assert.equal(T.stock(2,next.groups[2]).items,1)
})
