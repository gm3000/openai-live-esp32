// Only render a report on demand. Question labels come from the built-in decks.
function showReport(state){
  const report=document.getElementById('report')
  const all=state.groups.flatMap(g=>Object.values(g.stats))
  if(!all.length){
    report.innerHTML='<p class="empty">完成第一题后，就能在这里看到进步啦。</p>'
    return
  }
  const sum=field=>all.reduce((total,row)=>total+row[field],0)
  const average=r=>r?.timed?r.ms/r.timed/1000:null
  const seconds=r=>average(r)===null?'—':average(r).toFixed(1)+' 秒'
  const accuracy=(solo,n)=>Math.round(100*solo/n)+'%'
  const today=Trainer.day(Date.now())
  const week=Array.from({length:7},(_,i)=>{
    const key=today-6+i
    const d=new Date(key*86400000)
    const label=i===6?'今天':(d.getUTCMonth()+1)+'/'+d.getUTCDate()
    return {label,stats:state.days[key]}
  })
  const peak=Math.max(.1,...week.map(({stats})=>average(stats)||0))
  const bars=week.map(({label,stats})=>{
    const value=average(stats)
    const height=value===null?0:Math.max(4,Math.round(100*value/peak))
    return '<li aria-label="'+label+'，完成 '+(stats?.n||0)+' 题，平均 '+seconds(stats)+'">'+
      '<b>'+(value===null?'—':value.toFixed(1))+'</b><div><i style="height:'+height+'%"></i></div>'+
      '<span>'+label+'</span></li>'
  }).join('')
  const levels=Trainer.stages.map((_,i)=>all.filter(v=>Trainer.stage(v)===i).length)
  const titleOf=q=>q.t===0?q.a+' 个点':q.expression.join(' ')
  const weak=state.groups.flatMap((g,t)=>Object.entries(g.stats)
    .filter(([,v])=>v.weak).map(([id,v])=>({q:Trainer.lookup(t,id),v})))
    .sort((a,b)=>Number(b.v.weak==='help')-Number(a.v.weak==='help')||b.v.last-a.v.last)
  const practice=weak.slice(0,3).map(({q,v})=>{
    const skill=Trainer.crossing(q)?q.t===2?'进位加':'退位减':Trainer.types[q.t].skill
    return skill+' · '+titleOf(q)+'（'+(v.weak==='slow'?'稍慢':'用过提示')+'）'
  }).join('<br>')
  const active=week.filter(d=>d.stats?.n)
  const rate=d=>Math.round(100*d.stats.solo/d.stats.n)
  const trend=active.length>=2?'独立答对率 · '+active[0].label+' '+rate(active[0])+'% → '+
    active.at(-1).label+' '+rate(active.at(-1))+'%':'再练一天就能比较独立答对率'
  const groups=state.groups.map((g,t)=>{
    const practiced=Object.entries(g.stats)
    if(!practiced.length)return ''
    const mastered=practiced.filter(([,r])=>Trainer.stage(r)>0).length
    const rows=practiced.sort(([,a],[,b])=>a.level-b.level||b.last-a.last).map(([id,r])=>{
      const q=Trainer.lookup(t,id)
      const title=titleOf(q)
      const status=r.weak==='slow'?'再熟悉':r.weak==='help'?'再练练':Trainer.stages[Trainer.stage(r)]
      const age=Math.max(0,today-Trainer.day(r.last))
      return '<li><div><strong>'+title+'</strong><span class="level l'+Trainer.stage(r)+'">'+status+'</span></div>'+
        '<p>独立答对 '+r.solo+' / '+r.n+' 次 · '+seconds(r)+' · '+(age?age+' 天前':'今天')+'</p></li>'
    }).join('')
    return '<details><summary><strong>'+Trainer.types[t].skill+'</strong><span>练过 '+practiced.length+
      ' 道 · 掌握 '+mastered+' 道</span></summary><ul>'+rows+'</ul></details>'
  }).join('')
  const speed=[10,20,100].map(limit=>{
    const r=state.drills['4@'+limit],run=r?.lastRun
    if(!run)return ''
    const time=ms=>ms==null?'—':(ms/1000).toFixed(2)+' 秒'
    const note=run.record?'突破纪录，额外获得 1 只伙伴':run.eligible?'已达标':run.solo<Math.ceil((run.length||10)*.9)?'独立答对不足九成':'有效计时不完整'
    return '<p>'+limit+' 以内 · 最佳 '+time(r.best)+'<br>最近 '+run.solo+'/'+(run.length||10)+' · 平均 '+time(run.avg)+'（'+run.timed+' 题）<br>'+note+'</p>'
  }).join('')
  const battles=(state.battles||[]).slice(0,5).map(b=>{
    const name=Duel.foes[b.which].name
    const reward=b.win&&!Duel.foes[b.which].gift?Trainer.treasures[b.team].name+' +1':
      Trainer.types[b.team].name+' '+(b.delta>0?'+':'')+b.delta
    return '<p>'+name+' · '+Duel.topics[b.skill]+' · '+b.correct+'/'+b.total+' · '+(b.win?'胜利':'再接再厉')+' · '+reward+'</p>'
  }).join('')
  report.innerHTML='<dl><div><dt>完成题数</dt><dd>'+sum('n')+'</dd></div>'+
    '<div><dt>独立答对</dt><dd>'+accuracy(sum('solo'),sum('n'))+'</dd></div>'+
    '<div><dt>平均用时</dt><dd>'+seconds({ms:sum('ms'),timed:sum('timed')})+'</dd></div></dl>'+
    (battles?'<section id="battle-report"><h2>最近对战</h2>'+battles+'</section>':'')+
    (speed?'<section id="speed-report"><h2>速算 · 每题反应时间</h2>'+speed+'</section>':'')+
    '<section><h2>已练算式 · 掌握率 '+accuracy(all.length-levels[0],all.length)+'</h2>'+
    '<p class="progress">'+Trainer.stages.map((name,i)=>name+' '+levels[i]).join('　')+'</p>'+
    (practice?'<h2>下次再练</h2><p class="weak">'+practice+'</p>':'')+'</section>'+
    '<section><h2>近七天 · 平均用时（秒）</h2><ol>'+bars+'</ol><p>'+trend+'</p></section>'+
    '<h2>按题型查看</h2>'+groups+
    '<p class="note">第一次答对且没用提示，算独立答对。只统计独立答对的有效用时，开口或点数字就停表。掌握率按练过的不同题目计算。连续两次在 '+Trainer.slowMs/1000+' 秒内独立答对算掌握，三次算熟练。在此基础上，连续两次跨日都在 '+Trainer.fastMs/1000+' 秒内算自动化。重说时跳过计时。</p>'
}
