// Battle rules. The roster index is also the stable identifier in saved results.
const Duel=(()=>{
  const foes=[
    ['噗噗蝠','#9860ee','#43198f','#d5aaff',40,160,5,90,3,1],
    ['泡泡龙','#21b9b8','#11617e','#7cfbea',30,135,5,90,2,1],
    ['火花喵','#f56136','#a01c3c','#ffa872',60,180,4,95,4,1],
    ['棉花兔','#f278b1','#a62876','#ffd0e9',50,170,4,92,3,1],
    ['蘑菇仔','#ef525d','#922149','#ffaf94',80,200,3,95,5,2],
    ['冰角鲸','#43a5ef','#293f9d','#a9eaff',100,240,3,96,0,2],
    ['竹叶熊','#5cc976','#1c694e','#c6f799',120,216,2,95,0,2],
    ['雷电蜂','#fdb937','#c66023','#fff296',150,240,2,98,0,3],
    ['星冠王','#7554df','#30256c','#d5c2ff',200,200,1,100,0,3]
  ].map(([name,color,shade,light,n,full,limit,rate,gift,loss])=>
    ({name,color,shade,light,n,full,limit,rate,gift,loss,need:Math.ceil(n*rate/100)}))
  const topics=['识数','分合','加法','减法','凑十','混合']
  function shuffle(a){
    for(let i=a.length-1;i>0;i--){
      const j=Math.floor(Math.random()*(i+1))
      ;[a[i],a[j]]=[a[j],a[i]]
    }
    return a
  }
  function questions(s,skill,n){
    const signs=skill===5?shuffle(Array.from({length:n},(_,i)=>2+i%2)):Array(n).fill(skill)
    const pools=[],last=[]
    return signs.map(t=>{
      if(!pools[t]?.length){
        const pool=shuffle([...Trainer.deck(t,s.range).values()])
        // Avoid adjacent repeats at deck boundaries, even for complements to ten.
        if(pool.at(-1)===last[t])pool.unshift(pool.pop())
        pools[t]=pool
      }
      return last[t]=pools[t].pop()
    })
  }
  function settle(s,{id,skill,which,team,answers,range},now=Date.now()){
    const f=foes[which]
    if(s.battles?.some(v=>v.id===id))return s
    const n=answers.length
    const ms=answers.reduce((sum,v)=>sum+v.ms,0)
    if(!n||n>f.n||ms>f.full*1000||n<f.n&&ms!==f.full*1000)throw Error('unfinished battle')
    const correct=answers.filter(v=>v.ok).length
    const win=n===f.n&&correct>=f.need
    const next=Trainer.decode(Trainer.encode(s))
    Trainer.recordBattle(next,answers,now)
    const g=next.groups[team]
    const delta=win?f.gift||Trainer.treasures[team].cost:-Math.min(Trainer.stock(team,g).buddies,f.loss)
    if(delta>0){g.count+=delta;g.dailyCount+=delta}
    if(win&&!f.gift)g.redeemed++
    if(delta<0)g.rewardBase=(g.rewardBase||0)-delta
    const result={id,skill,which,team,range,correct,played:n,total:f.n,ms,win,delta,at:now}
    next.battles=[result,...next.battles||[]].slice(0,30)
    return Trainer.decode(Trainer.encode(next))
  }
  return {foes,topics,questions,settle}
})()
