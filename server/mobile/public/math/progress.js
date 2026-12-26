// The old v1 snapshot stays untouched. Only the paired home origin starts this client.
const FamilyMath=(()=>{
 const cacheKey='stackchan.math.family.v2'
 const legacyKey='stackchan.math.v1'
 const id=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,'0')).join('')
 const latest=s=>s.groups.reduce((time,g)=>Object.values(g.stats).reduce((t,v)=>Math.max(t,v.last),time),0)
 function counters(a,b,base){
   for(const k of ['n','solo','timed','ms'])a[k]=(a[k]||0)+b[k]-(base?.[k]||0)
 }
 function combineRounds(a,b){
   const prefer=b.plan.length&&!a.plan.length
   const r=prefer?{...b}:{...a}
   r.round=a.round+b.round
   if(a.blocks||b.blocks)r.blocks=(a.blocks||0)+(b.blocks||0)
   if(a.long||b.long)r.long=(a.long||0)+(b.long||0)
   if(a.best||b.best)r.best=Math.min(a.best||Infinity,b.best||Infinity)
   if(a.lastRun||b.lastRun)r.lastRun=a.lastRun||b.lastRun
   return r
 }
 // Independent pre-migration saves add all attempts. In a concurrent edit add
 // only the local delta since the last acknowledgement, never the shared prefix.
 function merge(remote,local,parent=null){
   if(!remote||remote===parent||remote===local&&!parent)return local
   let a=Trainer.decode(remote),b=Trainer.decode(local)
   const base=parent&&Trainer.decode(parent)
   if(!base&&latest(b)>latest(a))[a,b]=[b,a]
   const localBattles=base?(b.battles||[]).filter(battle=>
     ![...base.battles||[],...a.battles||[]].some(old=>old.id===battle.id)).reverse():[]
   if(a.battles||b.battles){
     const all=[...a.battles||[],...b.battles||[]]
     a.battles=[...new Map(all.map(r=>[r.id,r])).values()].sort((x,y)=>y.at-x.at).slice(0,30)
   }
   if(a.goals||b.goals){
     const goals={...b.goals,...a.goals}
     if(base)for(const [k,v] of Object.entries(b.goals||{})){
       if(JSON.stringify(a.goals?.[k])===JSON.stringify(base.goals?.[k]))goals[k]=v
     }
     a.goals=goals
   }
   for(const [day,row] of Object.entries(b.days)){
     counters(a.days[day]??={},row,base?.days[day])
   }
   for(const k of Object.keys(a.days).sort((x,y)=>y-x).slice(7))delete a.days[k]
   for(const name of ['mixes','drills']){
     for(const [k,r] of Object.entries(b[name])){
       const old=a[name][k]
       if(!base)a[name][k]=old?combineRounds(old,r):r
       else if(!old||JSON.stringify(old)===JSON.stringify(base[name][k]))a[name][k]=r
       else if(r.best)old.best=Math.min(old.best||Infinity,r.best)
     }
   }
   if(!base&&b.daily&&(!a.daily||b.daily.day>a.daily.day))a.daily=b.daily
   a.groups=a.groups.map((g,t)=>{
     const h=b.groups[t],prev=base?.groups[t]
     let out=g
     if(!base){
       out=combineRounds(g,h)
       out.stats=g.stats
       out.wide={...g.wide}
       for(const [k,r] of Object.entries(h.wide))out.wide[k]=g.wide[k]?combineRounds(g.wide[k],r):r
       out.legacy=g.legacy+h.legacy
       out.redeemed=g.redeemed+h.redeemed
       out.rewardBase=(g.rewardBase||0)+(h.rewardBase||0)
     }else{
       // A simultaneous change keeps the server's active plans. Extra independent
       // answers use the same non-plan accounting as mixed practice.
       for(const k of Object.keys(h.wide))if(!out.wide[k])out.wide[k]={...h.wide[k],plan:[],slot:0,round:0,long:undefined,blocks:undefined,streak:0,help:false}
       const spent=(h.rewardBase||0)-(prev.rewardBase||0)
       const losses=localBattles.filter(r=>r.team===t&&r.delta<0)
       const added=h.count-prev.count
       if(h.legacy<prev.legacy||h.redeemed<prev.redeemed||spent>losses.reduce((sum,r)=>sum-r.delta,0)){
         // A local reset clears the old balance, not concurrent earnings.
         out.rewardBase=Math.max(g.rewardBase||0,h.rewardBase||0)
         out.legacy=h.legacy
         out.redeemed=h.redeemed
       }else{
         // Two devices can spend the same partners before either reconnects.
         // Reserve direct prizes first. Never partially fill a manual order.
         const cost=Trainer.treasures[t].cost
         const prizes=localBattles.filter(r=>r.team===t&&r.win&&r.delta===cost).length
         const requested=h.redeemed-prev.redeemed-prizes
         let available=Trainer.stock(t,g).buddies+added-prizes*cost
         out.redeemed+=prizes
         for(const move of losses){
           move.delta=-Math.min(-move.delta,available)
           available+=move.delta
           out.rewardBase=(out.rewardBase||0)-move.delta
         }
         if(requested>0&&requested*cost<=available)out.redeemed+=requested
       }
     }
     out.count=g.count+h.count-(prev?.count||0)
     for(const [key,v] of Object.entries(h.stats)){
       const existing=out.stats[key],old=prev?.stats[key]
       if(old&&v.n===old.n)continue
       if(!existing){out.stats[key]=v;continue}
       const sum={...existing}
       counters(sum,v,old)
       out.stats[key]={...(v.last>existing.last?v:existing),n:sum.n,solo:sum.solo,ms:sum.ms,timed:sum.timed,
         mastered:!!(existing.mastered||v.mastered)}
     }
     const plans=[out,...Object.values(out.wide)]
     out.dailyN=Object.values(out.stats).reduce((n,v)=>n+v.n,0)-
       plans.reduce((n,r)=>n+5*(r.round+(r.long||0)+(r.blocks||0))+r.slot,0)
     out.dailyCount=base?g.dailyCount+h.count-prev.count:g.dailyCount+h.dailyCount
     return out
   })
   return Trainer.encode(Trainer.decode(Trainer.encode(a)))
 }
 async function post(body){
   const controller=new AbortController()
   const timer=setTimeout(()=>controller.abort(),8000)
   try{
     const r=await fetch('/math/progress',{method:'POST',headers:{'Content-Type':'application/json'},
       body:JSON.stringify(body),signal:controller.signal,cache:'no-store'})
     if(!r.ok&&r.status!==409)throw Error(r.status===401?'pair':'sync')
     const result=await r.json()
     if(!Number.isSafeInteger(result.rev)||result.rev<0)throw Error('revision')
     if(result.raw!==undefined)Trainer.decode(result.raw)
     return {...result,conflict:r.status===409}
   }finally{clearTimeout(timer)}
 }
 function client(storage,status,refresh,send=post){
   const read=()=>JSON.parse(storage.getItem(cacheKey))
   const write=c=>storage.setItem(cacheKey,JSON.stringify(c))
   const synced='已同步到 Mac mini'
   let running=false
   function save(raw){
     const c=read()
     if(!c)throw Error('missing cache')
     c.raw=raw
     write(c)
     status('同步中…')
     void sync()
   }
   // Freeze the in-flight operation on disk before sending. Later answers
   // coalesce in raw and are sent only after this operation is acknowledged.
   async function sync(){
     if(running)return
     running=true
     try{
       for(let i=0;i<12;i++){
         let c=read()
         if(!c){
           const old=storage.getItem(legacyKey)
           // Preserve the pre-upgrade import receipt, keyed by the source bytes.
           const original=old&&Trainer.decode(old)
           if(original){
             const {groups}=JSON.parse(old)
             original.groups.forEach((g,i)=>{if(groups[i].redeemed===undefined)delete g.redeemed})
           }
           const source=original?Trainer.encode(original):null
           const head=await send({rev:0})
           if(read())continue
           const base=head.raw||null
           const raw=source?merge(base,source):base
           c={rev:head.rev,base,raw}
           if(source)c.flight={op:id(),rev:c.rev,raw,source}
           write(c)
         }
         if(!Number.isSafeInteger(c.rev)||c.rev<0||c.raw===undefined||c.base===undefined)throw Error('cache')
         if(!c.flight&&c.raw!==c.base){
           c.flight={rev:c.rev,raw:c.raw,op:id()}
           write(c)
         }
         const req=c.flight||{rev:c.rev}
         const res=await send(req)
         const now=read()
         if(!now||now.rev!==c.rev||now.flight?.op!==c.flight?.op)continue
         if(!c.flight&&now.raw!==c.raw)continue
         if(res.rev<c.rev)throw Error('older database')
         if(res.conflict){
           if(!res.raw)throw Error('conflict')
           const source=req.source
           const raw=merge(res.raw,source||now.raw,source?null:c.base)
           write({rev:res.rev,base:res.raw,raw,flight:{rev:res.rev,raw,op:id(),source}})
           refresh()
           continue
         }
         if(c.flight){
           const base=res.raw??req.raw
           write({rev:res.rev,base,raw:now.raw===req.raw?base:now.raw})
           refresh()
           if(now.raw!==req.raw)continue
           if(req.source||res.rev!==req.rev+1)continue
         }else if(res.rev!==c.rev){
           if(!res.raw)throw Error('missing snapshot')
           write({rev:res.rev,base:res.raw,raw:res.raw})
           refresh()
         }
         status(synced)
         return
       }
       status('本机已保存，等待同步')
     }catch(e){
       status(e.message==='pair'?'需要重新配对':'未同步，请检查网络或存档')
     }finally{running=false}
   }
   return {save,sync,raw:()=>read()?.raw??null,ready:()=>!!read(),importing:()=>!!read()?.flight?.source,pending:()=>!!read()?.flight||read()?.base!==read()?.raw}
 }
 return {merge,client,cacheKey}
})()
