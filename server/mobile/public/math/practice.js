const {types,question,transition}=Trainer
const $=s=>document.querySelector(s)
const stage=$('#stage'), apple=$('#apple')
const reduceMotion=matchMedia('(prefers-reduced-motion: reduce)')
const prompts=['数圆点','分与合','练加法','练减法','凑十']
// Keep test fixtures separate even when automation runs against the paired page.
const testSession=navigator.webdriver||['localhost','127.0.0.1','[::1]'].includes(location.hostname)
const sharedHome=!testSession&&location.origin==='https://192.168.0.120:47822'
const progressKey=sharedHome?FamilyMath.cacheKey:testSession?'stackchan.math.test.v1':'stackchan.math.preview.v1'
function syncStatus(message){
 $('#location').textContent=message
 $('#connection').textContent=message
 const warn=!message.startsWith('已同步')&&message!=='同步中…'
 $('#syncWarning').hidden=!warn
 $('#syncWarning').textContent=message
}
const family=sharedHome?FamilyMath.client({getItem:k=>localStorage.getItem(k),setItem:(k,v)=>localStorage.setItem(k,v)},syncStatus,reloadProgress):null
const readRaw=()=>family?family.raw():localStorage.getItem(progressKey)
let savedRaw=null, locked=false, hideTimer, hintTimer, since=null
function temporary(){
  $('#temporary').hidden=false
  $('#location').textContent='本次练习暂时无法保存'
}
function loadProgress(){
  try{
    savedRaw=readRaw()
    return Trainer.decode(savedRaw)
  }catch{
    temporary()
    return Trainer.fresh()
  }
}
let state=loadProgress()
const mic=new AnswerMic($('#mic'),(digit,time)=>answer(digit,true,time))
mic.onWait=()=>{since=null;clearTimeout(hintTimer)}
mic.onReady=()=>{
 if(question(state).t===0)drawQuestion()
 beginTiming()
}
function beginTiming(){
 clearTimeout(hintTimer)
 $('#hint').classList.remove('glow')
 since=null
 if(document.hidden||state.tab!=='play'||Trainer.current(state).help||mic.current&&!mic.current.node)return
 since=performance.now()
 hintTimer=setTimeout(()=>{
   $('#hint').classList.add('glow')
   apple.classList.add('curious')
 },6500)
}
function reloadProgress(){
 if(locked||!$('#temporary').hidden)return
 try{
   if(readRaw()===savedRaw)return
 }catch{temporary();return}
 pauseClock()
 finishText=''
 mic.stop()
 state=loadProgress()
 badges.forEach((_,i)=>updateCount(i,state.groups[i].count))
 draw()
 if($('#journal').open)showReport(state)
 if($('#shop').open){
   const requested=quantity
   renderTrade(tradeType,requested)
   if(requested!==quantity){
     $('#redeem').disabled=true
     $('#remainder').textContent='伙伴数量变了，请重新选择。'
   }
 }
}
function saveProgress(next){
 if(!$('#temporary').hidden)return !family
 try{
   if(readRaw()!==savedRaw){
     reloadProgress()
     return false
   }
   const data=Trainer.encode(next)
   if(data!==savedRaw){
     if(family)family.save(data)
     else localStorage.setItem(progressKey,data)
   }
   savedRaw=data
 }catch{temporary();return !family}
 return true
}
window.addEventListener('storage',event=>{
 if(event.key===progressKey||event.key===null)reloadProgress()
})
window.addEventListener('pageshow',reloadProgress)
document.addEventListener('visibilitychange',()=>{
 if(document.hidden){
   mic.onWait()
   if(state.tab==='play'&&!locked){pauseClock();saveProgress(state)}
 }else if(state.tab==='play'&&!locked){reloadProgress();startClock()}
 else {reloadProgress();if(state.tab==='intro')select(state.t)}
})
mic.canAnswer=()=>!locked&&state.tab==='play'&&!draft
mic.wide=()=>Trainer.answerLimit(state)>10
if(!mic.available){
 $('#manual').hidden=$('#home').hidden=$('#start svg').hidden=true
 $('#privacy').textContent='本地预览 · 点数字回答'
}
// Use the same silhouettes on the carrying pole and in the tiny counters.
$('#roster').innerHTML=types.map((_,i)=>
 '<button class="buddy"><div class="stock">'+art(i)+'<span>0</span></div>'+
 '<div class="loot" hidden>'+treasure(i)+'<b></b></div></button>'
).join('')
const badges=[...document.querySelectorAll('.buddy')]
function updateCount(i,total,incoming=0){
 const badge=badges[i], type=types[i], prize=Trainer.treasures[i]
 const {buddies,items}=Trainer.stock(i,state.groups[i],total)
 const num=buddies+incoming
 badge.querySelector('span').textContent=num
 badge.querySelector('span').classList.toggle('long',num>=100)
 const loot=badge.querySelector('.loot')
 loot.hidden=!items
 loot.querySelector('b').textContent=items
 badge.title=type.skill+' · '+prize.cost+' 只'+type.name+'换 1 个'+prize.name
 badge.setAttribute('aria-label',badge.title+'，已有 '+num+' 只，宝物 '+items+' 个')
 $('#exchange').classList.toggle('available',state.groups.some((g,t)=>Trainer.stock(t,g).buddies>=Trainer.treasures[t].cost))
}
const rangeSelect=$('#range'),dailyButton=$('#daily')
const dailyNames=['数感热身','口算练习','巩固一下']
function todayInfo(){
 return state.daily?.day===Trainer.day(Date.now())?state.daily:null
}
const clockText=seconds=>[Math.floor(seconds/60),seconds%60].map(n=>String(n).padStart(2,'0')).join(':')
let anchor=null, tick, finishText=''
function updateClock(){
 const r=Trainer.current(state)
 const elapsed=(r.usedMs||0)+(anchor===null?0:performance.now()-anchor)
 const limit=Trainer.goal(state).seconds
 const clock=$('#clock')
 clock.querySelector('strong').textContent=clockText(Math.floor(elapsed/1000))
 clock.querySelector('small').textContent=limit?' / '+clockText(limit):''
 clock.querySelector('div').hidden=!limit
 clock.classList.toggle('over',!!limit&&elapsed>=limit*1000)
 if(limit)clock.querySelector('i').style.width=Math.min(100,elapsed/(limit*10))+'%'
 $('#step').textContent=(r.slot+1)+' / '+r.plan.length
}
function startClock(){
 if(anchor!==null||state.tab!=='play'||document.hidden)return
 anchor=performance.now()
 updateClock()
 tick=setInterval(updateClock,250)
}
function pauseClock(){
 clearInterval(tick)
 if(anchor!==null&&state.tab==='play'){
   const r=Trainer.current(state)
   r.usedMs=(r.usedMs||0)+Math.round(performance.now()-anchor)
 }
 anchor=null
}
function activeMode(){
 return state.today&&todayInfo()?.round===3?{...state,today:false}:state
}
const seconds=ms=>ms==null?'—':(ms/1000).toFixed(2)+' 秒'
function select(t){
 const info=todayInfo(),done=info?.round||0
 const daily=state.today&&done<3
 const playing=state.tab==='play'
 const focus=playing?question(state).t:daily?-1:state.focus||t
 badges.forEach((badge,i)=>badge.setAttribute('aria-pressed',(state.mixed||state.focus===4)&&!playing?i===2||i===3:i===focus))
 const group=daily?info:state.mixed||state.focus?Trainer.current(state):Trainer.single(state)
 const name=daily?dailyNames[done]:state.focus===4?'速算':state.mixed?'练加减':state.focus===2?'进位加':state.focus===3?'退位减':prompts[t]
 const speed=state.focus===4, run=group?.lastRun
 const settings=Trainer.goal(activeMode())
 const length=group?.plan.length||settings.size
 const toggle=$('#length')
 toggle.textContent=length+' 题 · '+(settings.seconds?clockText(settings.seconds):'不限时')
 toggle.setAttribute('aria-label',name+'，'+toggle.textContent+'，设置题数和目标用时')
 const score=$('#score')
 score.hidden=!speed&&!finishText
 score.textContent=finishText
 if(speed){
   const best=group?.best?'最佳 '+seconds(group.best):'独立答对 '+Math.ceil(length*.9)+' 题可上榜'
   const label=run?.record?'新纪录 ＋1 · ':run&&!run.eligible&&run.solo>=Math.ceil((run.length||10)*.9)?'计时不全 · ':''
   score.textContent=finishText?finishText+(run?.record?' · 新纪录':' · '+seconds(run?.avg)+'/题'):
     run?label+run.solo+'/'+(run.length||10)+' · 平均 '+seconds(run.avg)+(group.best?' · '+best:''):'加减混合 · '+best
 }
 $('#focus').value=String(state.focus)
 $('.drill').classList.toggle('selected',!!state.focus)
 $('#mixed').setAttribute('aria-pressed',String(state.mixed))
 $('#start span').textContent=(group?.plan.length?'继续':'')+name
 dailyButton.setAttribute('aria-pressed',String(daily))
 dailyButton.querySelector('span').textContent=done===3?'今日完成':'今日练习'
 dailyButton.querySelector('b').textContent=done+'/3'
 dailyButton.setAttribute('aria-label',dailyButton.textContent.trim())
 dailyButton.disabled=done===3
 // A partially completed daily set keeps its original range.
 rangeSelect.disabled=!!(daily&&info?.plan.length)
 rangeSelect.value=String(rangeSelect.disabled?info.limit:state.range)
}
function setMode(next){
 if(locked||state.tab!=='intro'||!saveProgress(next))return
 state=next
 finishText=''
 select(state.t)
}
const goals=$('#goals')
let editSnapshot
for(const n of Trainer.sizes)$('#size').add(new Option(n+' 题',n))
function setTarget(secs){
 $('#minutes').value=Math.floor(secs/60)
 $('#seconds').value=secs%60
}
for(const b of document.querySelectorAll('#presets button'))b.onclick=()=>setTarget(Number(b.value))
$('#length').onclick=()=>{
 if(locked||state.tab!=='intro')return
 const mode=activeMode(),current=Trainer.current(mode)
 const settings=Trainer.goal(mode)
 editSnapshot=savedRaw
 $('#goalTitle').textContent=mode.today?'今日练习':$('#start span').textContent.replace(/^继续/,'')
 $('#size').value=settings.size
 setTarget(settings.seconds)
 $('#goalNote').textContent=(current?.plan.length?'已开始的这轮保留原题数，新题数下轮生效。':'')+'到时提醒，可以继续答完。'
 goals.showModal()
}
$('#dismissGoal').onclick=()=>goals.close()
$('#goalForm').onsubmit=event=>{
 event.preventDefault()
 goals.close()
 if(editSnapshot!==savedRaw)return
 const size=Number($('#size').value),seconds=Number($('#minutes').value)*60+Number($('#seconds').value)
 const key=Trainer.goalKey(activeMode())
 setMode({...state,goals:{...state.goals,[key]:{size,seconds}}})
}
rangeSelect.onchange=()=>setMode(transition(state,'range'+rangeSelect.value))
dailyButton.onclick=()=>setMode({...state,focus:0,mixed:false,today:!state.today,daily:todayInfo()||Trainer.newDay()})
$('#mixed').onclick=()=>setMode({...state,focus:0,today:false,mixed:!state.mixed})
$('#focus').onchange=()=>setMode({...state,today:false,mixed:false,focus:Number($('#focus').value)})
function dots(first,second=0,kind='b'){
 const size=first+second>10?20:10
 return '<div class="dots'+(size>10?' double':'')+'" aria-label="圆点图">'+Array.from({length:size},(_,i)=>
   '<i class="'+(i<first?'a':i<first+second?kind:'')+'"></i>').join('')+'</div>'
}
function aid(t,q,{cue,again}){
 const split=Trainer.bridge(q)
 if(split){
   const {a,b}=q,op=t===2?'＋':'−'
   let line
   if(again&&t===3&&a>10&&b<10)line=(a-10)+' ＋ <b>(10 − '+b+')</b>'
   else if(split.borrow)line=a===10?b+' ＋ ? ＝ 10':split.base+' ＋ (10 − '+b+')'
   else if(!split.rest)line=b<10?a%10+' 和 '+b+' 凑十':'整十 · '+a/10+' '+op+' '+b/10
   else line=a+' '+op+' '+split.first+' <b>'+op+' '+split.rest+'</b>'
   const grid=q.size<=20?(t===2?dots(a,b):dots(a-b,b,'removed')):''
   const prompt=cue==='sign'?(t===2?'看清加号':'看清减号'):cue==='one'?'只差 1':''
   return '<div class="bridge">'+grid+'<div>'+(prompt?'<small>'+prompt+'</small>':'')+line+'</div></div>'
 }
 if(t===2||t===3){
   const prompt=cue==='sign'?(t===2?'加起来':'拿走一些'):cue==='one'?'只差 1，再数数':''
   if(prompt)return '<div class="bridge">'+(q.size>20?'':t===2?dots(q.a,q.b):dots(q.a-q.b,q.b,'removed'))+'<div>'+prompt+'</div></div>'
 }
 if(q.size>20){
   const add=t===2
   const a=q.a,b=q.b,ones=b%10
   const step=add?10-a%10:a%10
   const first=b>=10?b-ones:step
   const op=add?'加':'减'
   let hint
   if(first>0&&first<b)hint='先'+op+first+'，再'+op+(b-first)
   else if(ones===0)hint='想一想，'+op+'几个十？'
   else if(!add&&!step)hint='借一个十，先算 10 − '+b
   else hint='先算个位 '+a%10+(add?' ＋ ':' − ')+b
   if(t===1)hint=a+' − '+b+' = ?'
   return '<span class="clue">'+hint+'</span>'
 }
 if(t===1)return dots(q.b,q.a-q.b)
 if(t===2)return dots(q.a,q.b)
 if(t===3)return dots(q.a-q.b,q.b,'removed')
 if(t===4)return dots(q.a,10-q.a,'missing')
}
function multi(){
 return state.mixed||state.focus===4||Trainer.answerLimit(state)>10
}
function drawQuestion(solved=false,praise=''){
 clearTimeout(hideTimer)
 const group=Trainer.current(state), q=question(state),t=q.t
 const display=$('#problem'), middle=$('#middle')
 const progress=group.slot+Number(solved)
 display.classList.toggle('wide',multi())
 display.setAttribute('aria-label',t===0?'有几个圆点？':q.expression.join(' ').replace('?',solved?q.answer:'多少'))
 display.innerHTML=t===0&&!solved?dots(q.a):equation(q,solved)
 if(t===0&&!group.help&&!solved){
   hideTimer=setTimeout(()=>{display.innerHTML=equation(q,false)},1600)
 }
 if(solved&&praise&&praise!=='答对啦'){
   middle.setAttribute('aria-label',praise)
   middle.innerHTML='<span class="praise">'+praise+'</span>'
 }else if(t!==0&&group.help&&!solved){
   middle.innerHTML=aid(t,q,group)
   middle.setAttribute('aria-label','计算提示 '+middle.textContent)
 }else{
   middle.setAttribute('aria-label','完成 '+progress+' 题，共 '+group.plan.length+' 题')
   middle.innerHTML=group.plan.length>10?'<div class="trail"><i style="width:'+100*progress/group.plan.length+'%"></i></div>':Array.from({length:group.plan.length},(_,i)=>
     '<i class="'+(i<progress?'done':i===progress?'now':'')+'"></i>').join('')
 }
}
function draw(){
 startClock()
 clearTimeout(hideTimer)
 const playing=state.tab==='play'
 stage.className=playing?'playing':''
 apple.className=''
 $('#play').hidden=!playing
 $('#launch').hidden=playing
 resetInput()
 select(state.t)
 if(playing){
   const q=question(state)
   apple.classList.toggle('curious',Trainer.current(state).help)
   $('#keys').classList.toggle('wide',multi())
   const ten=q.t===0
   $('#n10').hidden=!ten
   $('#n0').hidden=ten
   $('#undo').hidden=$('#send').hidden=!multi()
   $('#send').disabled=$('#undo').disabled=true
   drawQuestion()
 }
 beginTiming()
}
function act(action){
 if(locked)return
 mic.cancel()
 pauseClock()
 finishText=''
 const next=transition(state,action)
 if(!saveProgress(next))return
 state=next
 if(state.tab!=='play')mic.stop()
 draw()
 if(state.tab==='play')mic.arm()
}
badges.forEach((badge,i)=>{
 updateCount(i,state.groups[i].count)
 badge.onclick=()=>{
   if(locked||!state.focus&&!state.mixed&&!state.today&&state.t===i)return
   if(state.tab==='play')act('pick'+i)
   else setMode({...state,t:i,today:false,mixed:false,focus:0})
 }
})
$('#history').onclick=()=>{
 if(locked)return
 if(family)void family.sync()
 showReport(state)
 $('#journal').showModal()
 $('#journal').scrollTop=0
}
$('#dismiss').onclick=()=>$('#journal').close()
const shop=$('#shop')
let tradeType,quantity
const partners=types.map((type,i)=>{
 const button=document.createElement('button')
 button.innerHTML=art(i)+'<span></span>'
 button.onclick=()=>renderTrade(i,1)
 $('#partners').append(button)
 return button
})
function renderTrade(t,n){
 tradeType=t
 const {name,cost}=Trainer.treasures[t]
 const {buddies,items}=Trainer.stock(t,state.groups[t])
 const limit=Math.floor(buddies/cost)
 quantity=Math.max(1,Math.min(n,limit))
 partners.forEach((button,i)=>{
   const count=Trainer.stock(i,state.groups[i]).buddies
   button.querySelector('span').textContent=count
   button.setAttribute('aria-label',types[i].name+' '+count+' 只')
   button.setAttribute('aria-pressed',i===t)
 })
 $('#tradeIcon').innerHTML=treasure(t)+'<span>'+name+' × <b>'+items+'</b></span>'
 $('#tradeRate').textContent=cost+' 只'+types[t].name+'换 1 件'
 $('#pieces').textContent=quantity+' 件'
 $('#fewer').disabled=quantity<=1
 $('#more').disabled=quantity>=limit
 $('#redeem').disabled=!limit||!$('#temporary').hidden
 $('#remainder').textContent=!$('#temporary').hidden?'存档不可用，暂时不能兑换':limit?
   '用掉 '+quantity*cost+' 只，还剩 '+(buddies-quantity*cost)+' 只'+types[t].name:
   '还差 '+(cost-buddies)+' 只'+types[t].name
}
$('#exchange').onclick=()=>{
 if(locked||state.tab!=='intro')return
 reloadProgress()
 const ready=state.groups.map((g,t)=>Trainer.stock(t,g).buddies>=Trainer.treasures[t].cost)
 const t=state.focus===2||state.focus===3?state.focus:state.t
 renderTrade(ready[t]||!ready.includes(true)?t:ready.indexOf(true),1)
 shop.showModal()
 shop.scrollTop=0
 if(family)void family.sync()
}
$('#fewer').onclick=()=>renderTrade(tradeType,quantity-1)
$('#more').onclick=()=>renderTrade(tradeType,quantity+1)
$('#cancelTrade').onclick=()=>shop.close()
$('#redeem').onclick=async()=>{
 if(locked||!shop.open)return
 const t=tradeType,n=quantity
 const next=Trainer.redeem(state,t,n)
 if(!next||!saveProgress(next)||!$('#temporary').hidden){
   $('#remainder').textContent='存档有变化或无法保存，未兑换。请重新打开。'
   $('#redeem').disabled=true
   return
 }
 state=next
 locked=true
 shop.close()
 stage.className='joining'
 try{
   if(!reduceMotion.matches&&!document.hidden)await deliver(t,state.groups[t].count)
   $('#notice').textContent='兑换了 '+n+' 件'+Trainer.treasures[t].name
 }finally{
   updateCount(t,state.groups[t].count)
   locked=false
   draw()
   reloadProgress()
 }
}
const rewards=$('#rewards')
function requestReset(){
 if(locked||state.tab!=='intro'||rewards.open)return
 reloadProgress()
 $('#journal').close()
 const snapshot=savedRaw
 let buddies=0,items=0
 state.groups.forEach((g,i)=>{
   const stock=Trainer.stock(i,g)
   buddies+=stock.buddies
   items+=stock.items
 })
 const confirm=$('#confirmReset')
 const status=$('#balance')
 confirm.disabled=!$('#temporary').hidden||!(buddies||items)
 status.textContent=!$('#temporary').hidden?'无法读取存档，未清空。':
   buddies||items?'将清空 '+buddies+' 个伙伴和 '+items+' 件宝物。':'伙伴和宝物已经是零。'
 confirm.onclick=()=>{
   const next=Trainer.clearRewards(state)
   if(snapshot!==savedRaw||!saveProgress(next)||!$('#temporary').hidden){
     status.textContent='存档有变化或无法保存，未清空。请刷新后重试。'
     confirm.disabled=true
     return
   }
   state=next
   badges.forEach((_,i)=>updateCount(i,state.groups[i].count))
   rewards.close()
   draw()
 }
 rewards.showModal()
}
$('#resetRewards').onclick=requestReset
$('#cancelReset').onclick=()=>rewards.close()
function startRound(spoken){
 if(locked||state.tab!=='intro')return
 const daily=state.today&&todayInfo()?.round!==3
 act(daily?'daily':state.mixed?'mixed':state.focus?'focus'+state.focus:'pick'+state.t)
 if(spoken&&state.tab==='play')mic.start()
}
$('#start').onclick=()=>startRound(true)
$('#manual').onclick=()=>startRound(false)
$('#back').onclick=()=>act('back')
$('#problem').onclick=$('#hint').onclick=()=>act('hint')

const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms))
function center(box){
 return [box.left+box.width/2,box.top+box.height/2]
}
// Fly from just below the smile to the chosen icon, even on a 320 × 240 screen.
async function arrive(i,t,total){
 const guest=document.createElement('div'), tray=$('#guests')
 guest.className='guest'
 guest.innerHTML=art(t,i%2===0)
 tray.append(guest)
 const rect=guest.getBoundingClientRect(), size=rect.width, area=tray.getBoundingClientRect()
 const target=badges[t].querySelector('svg'), box=target.getBoundingClientRect()
 const [tx,ty]=center(box), [cx,cy]=center(apple.getBoundingClientRect())
 const offset=i-(total-1)/2, side=offset<0?-1:1
 const x=cx+offset*Math.min(size*1.04,(area.width-size)/(total-1))
 const y=Math.min(area.bottom-size*.66,cy+Math.min(area.width*.17,area.height*.17)+size*.7)
 guest.style.left=x-size/2-area.left+'px'
 guest.style.top=y-rect.height/2-area.top+'px'
 const pose=(dx,dy,angle,sx,sy=sx)=>'translate('+dx+'px,'+dy+'px) rotate('+angle+'deg) scale('+sx+','+sy+')'
 const frames=[
   {offset:0,opacity:0,transform:pose(0,size*.45,-16*side,.35)},
   {offset:.15,opacity:1,transform:pose(0,-size*.145,9*side,1.04)},
   {offset:.25,transform:pose(0,0,0,1.08,.89)},
   {offset:.32,transform:pose(0,-size*.04,0,1)},
   {offset:.48,transform:pose(0,0,0,1)},
   {offset:.55,transform:pose(0,size*.08,-6*side,1.1,.78)}
 ]
 // Pass the outer edge of the cheek before curving back to the counter.
 const flank=cx+side*Math.min(area.width*.376,area.height*.53)
 const dx=tx-x,dy=ty-y,bend=flank-(x+tx)/2
 for(let j=1;j<=14;j++){
   const p=j/14, scale=1-(1-box.width/size)*p
   const px=x+dx*p+bend*Math.sin(Math.PI*p), margin=size*scale/2
   frames.push({offset:.55+.45*p,opacity:1,transform:pose(
     Math.max(area.left+margin,Math.min(area.right-margin,px))-x,dy*Math.pow(p,1.2),
     side*18*Math.sin(2*Math.PI*p),scale)})
 }
 await guest.animate(frames,{duration:1160,delay:i*265,fill:'forwards'}).finished
 guest.remove()
 const counter=badges[t].querySelector('span')
 updateCount(t,state.groups[t].count-total,i+1)
 target.animate([{transform:'scale(1)'},{transform:'scale(1.38) rotate(9deg)'},{transform:'scale(1)'}],{duration:245})
 await counter.animate([{transform:'translateY(4px)',color:'var(--mint)'},
   {transform:'translateY(-5px) scale(1.35)',color:'var(--mint)'},{transform:'translateY(0)'}],
   {duration:255,easing:'ease-out'}).finished
}
function porter(t,right){
 const color=['#4b91ed','#64677a','#ff5045','#a551b8','#ffda33'][t]
 const flip=(t===0||t===4)!==right
 return '<div class="porter" style="--coat:'+color+';--face:'+(flip?-1:1)+'">'+
   '<i class="footstep"></i><i class="footstep"></i><i class="coat"></i>'+
   art(t)+'<i class="grip"></i></div>'
}
async function deliver(t,total){
 const tray=$('#guests'), parcel=document.createElement('div')
 parcel.className='delivery'
 parcel.innerHTML=porter(t,false)+'<div class="cargo">'+treasure(t)+'</div>'+porter(t,true)
 tray.append(parcel)
 const badge=badges[t], loot=badge.querySelector('.loot')
 try{
   const w=tray.clientWidth, size=parcel.offsetWidth
   const at=x=>'translateX('+x+'px)'
   const middle=(w-size)/2
   await parcel.animate([
     {transform:at(-size),offset:0,easing:'ease-out'},
     {transform:at(middle-size*.09),offset:.4},
     {transform:at(middle+size*.09),offset:.6,easing:'ease-in'},
     {transform:at(w),offset:1}
   ],{duration:2300,fill:'forwards'}).finished
   updateCount(t,total)
   await loot.animate([{transform:'scale(.6)',opacity:0},{transform:'scale(1.3)',offset:.6},
     {transform:'scale(1)',opacity:1}],{duration:360}).finished
 }finally{parcel.remove()}
}
async function collect(){
 const {earnedBy:t,reward,groups}=state
 const total=groups[t].count, after=Trainer.stock(t,groups[t])
 stage.className='joining'
 $('#play').hidden=true
 $('#launch').hidden=false
 try{
   if(!reduceMotion.matches&&!document.hidden){
     await Promise.all(Array.from({length:reward},(_,i)=>arrive(i,t,reward)))
   }
   $('#notice').textContent=reward+' 只'+types[t].name+'加入，现在有 '+after.buddies+' 只'
   await wait(250)
 }finally{
   updateCount(t,total)
   state=transition(state,'back')
   draw()
 }
}
let draft='',draftAt=null,heardOnce=false,oneTimer
function resetInput(){
 clearTimeout(oneTimer)
 oneTimer=null
 draft='';draftAt=null;heardOnce=false
}
function setBlank(text){
 const q=question(state)
 const blank=$('#problem .blank')
 if(blank)blank.textContent=text
 if(!text)$('#problem').innerHTML=equation(q,false)
 $('#send').disabled=$('#undo').disabled=!draft
}
async function answer(digit,spoken=false,time=performance.now()){
 if(locked||state.tab!=='play'||document.hidden)return
 const q=question(state)
 // An uncertain first voice response can be corrected before revealing a hint.
 if(spoken&&Number(digit)!==q.answer){
   const max=Trainer.answerLimit(state,q)
   if(Number(digit)>max||!heardOnce&&!Trainer.current(state).help){
     if(Number(digit)<=max)heardOnce=true
     apple.classList.add('curious')
     mic.arm('听到 '+digit+'，再说一次','retry')
     return
   }
 }
 mic.cancel()
 const elapsed=since===null||time===null?null:time-since
 pauseClock()
 const next=transition(state,digit,elapsed)
 if(next.tab==='end'){
   const r=Trainer.current(state),target=Trainer.goal(state).seconds
   finishText=r.plan.length+' 题 · '+clockText(Math.ceil(r.usedMs/1000))+(target?(r.usedMs<=target*1000?' · 达标！':' · 完成啦'):'')
 }
 // Commit the completed question and its reward before feedback or animation.
 if(!saveProgress(next))return
 resetInput()
 mic.onWait()
 $('#hint').classList.remove('glow')
 if(!next.msg){
   state=next
   const key=multi()?$('#send'):$('#n'+digit)
   key?.classList.add('retry')
   setTimeout(()=>key?.classList.remove('retry'),350)
   $('#notice').textContent='看看提示，再试试'
   draw()
   mic.arm(spoken?'听到 '+digit+'，再试试':'再试试','retry')
   return
 }
 locked=true
 if(next.tab==='end')mic.stop()
 apple.className='happy '+next.effect
 drawQuestion(true,next.msg)
 $('#notice').textContent=next.msg
 await wait(state.focus===4?105:next.effect==='happy'?350:next.effect==='solved'?520:650)
 state=next
 try{
   if(state.tab==='end')await collect()
   else draw()
 }finally{
   locked=false
   reloadProgress()
   mic.arm()
 }
}
function typeNumber(n,keyboard=false){
 if(locked||state.tab!=='play')return
 if(!multi()){
   // Physical keyboards can type 10. On screen it has its own one-tap key.
   if(oneTimer){
     clearTimeout(oneTimer)
     oneTimer=null
     if(n==='0')return answer('10',false,draftAt)
   }
   if(keyboard&&n==='1'&&!$('#n10').hidden){
     draftAt=performance.now()
     mic.cancel()
     oneTimer=setTimeout(()=>answer('1',false,draftAt),600)
     return
   }
   return answer(n)
 }
 if(Number(draft+n)>Trainer.answerLimit(state)){
   $('#undo').classList.add('retry')
   setTimeout(()=>$('#undo').classList.remove('retry'),260)
   return
 }
 if(!draft){
   mic.cancel()
   if(mic.current){
     mic.show('点 ✓ 确定')
     mic.current.timer=setTimeout(()=>mic.stop(),60000)
   }
   draftAt=performance.now()
 }
 draft=draft==='0'?n:draft+n
 setBlank(draft)
}
function undo(){
 if(locked||!draft)return
 draft=draft.slice(0,-1)
 setBlank(draft)
 if(!draft){draftAt=null;mic.arm()}
}
function submit(){
 if(!locked&&draft)answer(draft,false,draftAt)
}
for(const n of [1,2,3,4,5,6,7,8,9,0,10]){
 const button=document.createElement('button')
 button.textContent=n
 button.id='n'+n
 button.onclick=()=>typeNumber(String(n))
 $('#keys').append(button)
}
for(const [id,label,path,action] of [
 ['undo','删除一位','M10 5h11v14H10L3 12ZM12 9l6 6m0-6-6 6',undo],
 ['send','确定答案','M4 13l5 5L20 6',submit]
]){
 const button=document.createElement('button')
 button.id=id
 button.setAttribute('aria-label',label)
 button.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+path+'"/></svg>'
 button.onclick=action
 $('#keys').append(button)
}
document.addEventListener('keydown',event=>{
 if($('#journal').open||event.repeat||event.metaKey||event.ctrlKey||event.altKey||state.tab!=='play')return
 if(/^\d$/.test(event.key))typeNumber(event.key,true)
 if(event.key==='Escape')act('back')
 if(event.key==='Backspace'){event.preventDefault();undo()}
 if(event.key==='Enter'&&draft){event.preventDefault();submit()}
})
draw()
function checkReset(){
 if(new URLSearchParams(location.search).get('rewards')==='reset'){
   requestReset()
   window.history.replaceState(null,'',location.pathname)
 }
}
async function connectFamily(){
 const loading=$('#loading')
 if(!loading.open)loading.showModal()
 $('#retrySync').hidden=true
 await family.sync()
 try{
   if(family.ready()&&!family.importing()&&$('#temporary').hidden){
     reloadProgress()
     loading.close()
     checkReset()
     return
   }
 }catch{temporary()}
 $('#retrySync').hidden=false
}
if(family){
 $('#scope').textContent='会清空所有已配对设备的家庭奖励。'
 $('#loading').oncancel=e=>e.preventDefault()
 $('#retrySync').onclick=connectFamily
 const poll=()=>{
   if(!document.hidden&&!$('#loading').open&&!locked&&(state.tab==='intro'||family.pending()))void family.sync()
 }
 window.addEventListener('online',poll)
 window.addEventListener('pageshow',poll)
 document.addEventListener('visibilitychange',poll)
 setInterval(poll,15000)
 void connectFamily()
}else checkReset()
