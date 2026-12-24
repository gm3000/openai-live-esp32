import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'

// Load the same classic script the paired site and the file:// preview use.
const source=readFileSync(new URL('public/math/trainer.js',import.meta.url),'utf8')
const T=runInNewContext(source+'\nTrainer')
const start=new Date(2026,11,24,12).getTime()
const pick=(state=T.fresh(),t=2,now=start)=>T.transition(state,'pick'+t,null,now)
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
    let s=T.fresh()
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
    let s=pick(range(T.fresh(),n))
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
    let s=range(T.fresh(),limit)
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
  let s=daily(range(T.fresh(),100))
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
  let s=T.fresh()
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
