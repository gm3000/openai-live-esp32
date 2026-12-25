'use strict'
const $=s=>document.querySelector(s)
const {types}=Trainer,{foes,topics}=Duel
const game=$('#game'),boss=$('#boss'),squad=$('#squad'),face=$('#face'),problem=$('#problem')
const members=[],loot=[]
const integer=n=>Math.floor(Math.random()*n)
let skill=2,which=integer(foes.length),foe,mode,run=0,waiting,qs,num,correct,timeLeft,began,draft,alarm
let answers,team,range,paused=false,opening=false,spokenAt=null,committing=false
const type=()=>team
const sideArt=t=>art(t,t!==0)
const flip=shape=>'<g transform="translate(300 0) scale(-1 1)">'+shape+'</g>'
function monster(k,m){
 const wing='<g class="wing"><path fill="url(#skin)" stroke="'+m.shade+'" stroke-width="4" d="M78 141Q38 92 4 114Q22 124 17 150Q39 149 35 170Q58 159 66 185Z"/><path fill="#6137ab" d="M63 154Q49 120 18 119Q30 125 25 143Q46 142 41 159Z"/></g>'
 const horn='<path fill="url(#horn)" d="M78 116C44 103 32 67 45 36Q50 29 54 42Q64 68 103 74Z"/><path d="M43 65Q56 71 66 61M48 83Q72 90 82 69" fill="none" stroke="#d8924366" stroke-width="5"/>'
 const fin='<path fill="#f78da4" stroke="#ffbdac" stroke-width="6" stroke-linejoin="round" d="M68 89Q21 54 21 76L36 105Q-8 107 43 135Q18 172 69 158Z"/><path d="M29 82L66 123L22 115M39 145L66 123" fill="none" stroke="#fcbb95" stroke-width="5"/>'
 const ear='<path d="M54 125Q22 13 54 30L122 82Z" fill="url(#skin)"/><path d="M61 103L47 48Q47 41 57 50L98 83Z" fill="#81223d"/>'
 const foot='<ellipse fill="url(#skin)" cx="94" cy="234" rx="35" ry="22" transform="rotate(-13 94 234)"/>'
 const eye='<ellipse cx="103" cy="149" rx="27" ry="31" fill="#fff9ef"/><ellipse cx="111" cy="150" rx="20" ry="24" fill="#201931"/><ellipse cx="117" cy="141" rx="7" ry="8" fill="white"/><circle cx="105" cy="161" r="3.5" fill="#d7c9f3"/>'
 const brow='<path d="M81 109Q98 107 117 120" fill="none" stroke="#382041" stroke-width="10" stroke-linecap="round"/>'
 const cheek='<ellipse cx="73" cy="183" rx="17" ry="8" fill="#ff92ae" opacity=".85"/>'
 const pair=s=>s+flip(s)
 const rabbit=pair('<path d="M80 103Q3 -2 61 7Q91 13 115 84" fill="url(#skin)"/><path d="M83 82Q38 7 65 23Q80 34 98 84" fill="#ffc5d8"/>')
 const cap='<path d="M29 113C-16 70 96 8 144 10S302 65 269 111Q149 53 29 113" fill="#f95e54"/><g fill="#fff1cc"><ellipse cx="151" cy="37" rx="31" ry="21"/><ellipse cx="66" cy="65" rx="17" ry="13"/><ellipse cx="227" cy="67" rx="22" ry="16"/></g>'
 const whale=pair('<path d="M84 137Q-30 89 17 163Q35 189 90 190" fill="url(#skin)"/>')+'<path d="M129 86L149 2 172 85Z" fill="#d8f7ff"/><path d="M143 33l14-5m-19 28 23-8" stroke="#83d8fb" stroke-width="7"/>'
 const bear=pair('<circle cx="72" cy="79" r="42" fill="#143c3b"/><circle cx="72" cy="79" r="25" fill="#61b581"/>')+'<path d="M154 78Q119 17 217 13Q216 59 154 78" fill="#a6ed75"/>'
 const bee=pair('<ellipse cx="59" cy="112" rx="42" ry="72" fill="#c1e7ff" transform="rotate(-35 59 112)"/><path d="M115 79L87 24" stroke="#563531" stroke-width="10"/><circle cx="87" cy="22" r="16" fill="#ffc634"/>')
 const crown=pair(wing)+'<path d="M98 87L76 24 120 47 149 5 182 46 225 22 203 85Z" fill="url(#horn)"/><path d="M151 23L165 44 151 59 136 44Z" fill="#e33077"/>'
 const extra=[rabbit,cap,whale,bear,bee,crown]
 return `<svg viewBox="0 0 300 265" role="img" aria-label="${m.name}">
 <defs><radialGradient id="skin" cx=".36" cy=".23" r=".81"><stop stop-color="${m.light}"/><stop offset=".54" stop-color="${m.color}"/><stop offset="1" stop-color="${m.shade}"/></radialGradient><linearGradient id="horn" x2="0" y2="1"><stop stop-color="#fff5c8"/><stop offset=".5" stop-color="#ffd565"/><stop offset="1" stop-color="#ef8a35"/></linearGradient></defs>
 <ellipse cx="150" cy="246" rx="104" ry="14" fill="#061f31" opacity=".4"/>
 ${pair(foot)}${[pair(wing+horn),pair(fin)+'<path d="M146 96Q92 30 141 29Q166 32 146 69Q171 13 198 35Q224 65 146 96" fill="url(#skin)"/>',pair(ear)+'<path fill="url(#horn)" d="M103 90Q130 66 114 37Q147 46 149 65Q174 47 168 8Q215 53 184 88Z"/>'][k]||extra[k-3]}
 <path d="${['M52 153Q43 126 67 99L55 95Q67 80 95 77Q110 58 145 57Q143 39 124 41Q147 18 169 57L187 42L186 62Q234 73 250 122L259 115Q267 132 254 156Q271 218 209 236Q152 258 86 233Q38 215 45 179L32 177Z','M48 152Q63 51 156 61Q234 62 253 149C262 184 283 214 229 235Q150 255 71 236Q18 221 48 152','M51 146Q40 80 122 71Q243 55 250 141L266 137L256 169L269 177Q254 240 158 243Q66 247 36 185L49 171L31 165Z'][k%3]}" fill="url(#skin)"/>
 <path d="M87 91Q106 75 133 74" stroke="white" stroke-width="8" opacity=".24" fill="none" stroke-linecap="round"/>
 ${k===1?'<ellipse cx="152" cy="212" rx="68" ry="27" fill="#97fff8" opacity=".48"/>':''}
 ${k===2?pair('<path d="M47 135l31 11-30 8M58 193l27 5-15 11" fill="#952448"/>'):''}
 ${k===6?pair('<ellipse cx="101" cy="148" rx="40" ry="44" fill="#13363e"/>'):''}
 ${k===7?pair('<path d="M55 121l24 13-22 13m-8 19 29 8-21 12" fill="#5c3540"/>'):''}
 ${k===4?cap:''}
 ${k===8?'<path fill="#ffec8a" d="M150 58l7 15 17 3-12 12 2 17-14-9-15 9 3-17-13-12 17-3Z"/>':''}
 ${pair(cheek)}
 <g class="normal"><g class="lids">${pair(eye)}</g>${![1,3,4,6].includes(k)?pair(brow):''}</g>
 <g class="pain" stroke="#312038" stroke-linecap="round" stroke-width="10"><path d="M86 140l31 29m0-29-31 29m98-29 31 29m0-29-31 29"/></g>
 <g class="smug" fill="none" stroke="#281a33" stroke-width="11" stroke-linecap="round"><path d="M78 153q25-43 45 0m55 0q21-43 45 0"/></g>
 <path fill="#341b39" d="M109 183Q150 199 191 183Q184 225 149 225Q118 224 109 183"/>
 <path fill="#ff869d" d="M127 213Q148 195 172 214Q151 233 127 213"/>
 <path fill="#fffcf1" d="M115 185l8 18 11-13m32 0 12 13 7-18"/>
 ${pair('<path d="M57 172Q81 173 86 194Q82 217 55 206Q31 194 57 172" fill="url(#skin)"/>')}
 </svg>`
}
function island(i){
 const a=i?'#73dcb4':'#9e95ea',b=i?'#236f72':'#5c519d'
 return `<svg class="island" viewBox="0 0 400 164">
 <defs><linearGradient id="rock${i}" x2=".25" y2="1"><stop stop-color="${b}"/><stop offset="1" stop-color="#17233c"/></linearGradient></defs>
 <path fill="url(#rock${i})" d="M20 60L366 51L374 80L336 108L307 110L279 137L188 155L115 130L72 124L62 100L30 86Z"/>
 <path fill="#09163044" d="M30 82l44 17 14 21-16 4-10-24ZM125 110l60 8 4 37-31-12ZM253 114l58-13-32 36-33 6Z"/>
 <path fill="${b}" d="M20 46Q-6 86 66 85Q86 111 127 99C164 133 181 107 216 118Q248 130 264 101Q303 118 329 91Q400 95 376 46Z"/>
 <ellipse cx="200" cy="56" rx="180" ry="42" fill="${a}"/>
 <ellipse cx="200" cy="63" rx="157" ry="26" fill="${b}" opacity=".48"/>
 ${[0,1].map(j=>`<g transform="translate(${j*400} ${j*12}) scale(${j?-1:1} 1)"><path fill="${b}" d="M54 64Q-2 59 3 25Q24 25 36 43Q19 20 42 4Q51 11 52 44Q65 18 76 27Q73 54 54 64"/><path fill="${a}" d="M51 65Q22 67 15 41Q36 43 51 65Q46 24 61 26L63 52Z"/><path stroke="#ffeeba" stroke-width="5" d="M77 52l-4-22"/><path d="M55 36Q64 2 88 28Q95 35 55 36" fill="#ff9489"/><circle cx="69" cy="26" r="4" fill="#fff1dd"/></g>`).join('')}
 ${[85,115,270,302].map((x,j)=>`<path fill="none" stroke="#fff8ac" stroke-width="5" stroke-linecap="round" d="M${x} ${78+j%2*6}l6 -5"/>`).join('')}
 </svg>`
}
const symbols=['M4 5h16M4 12h16M4 19h9','M22 12A10 10 0 1 1 2 12a10 10 0 1 1 20 0M12 6v6l4 2','M14 2L4 14h7l-1 8 10-12h-7Z','M22 12A10 10 0 1 1 2 12a10 10 0 1 1 20 0M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0']
const icon=d=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><path d="${d}"/></svg>`
const point=el=>{const a=el.getBoundingClientRect(),b=game.getBoundingClientRect();return [a.left-b.left+a.width/2,a.top-b.top+a.height/2]}
const reduce=matchMedia('(prefers-reduced-motion:reduce)').matches
const wait=t=>new Promise(r=>setTimeout(r,t))
const motion=(el,frames,ms,delay=0)=>el.animate(frames,{duration:reduce?1:ms,delay:reduce?0:delay,easing:'ease-in-out',fill:'backwards'}).finished.catch(()=>{})
function create(parent,cls,html=''){
 const el=document.createElement('div')
 el.className=cls;el.innerHTML=html;parent.append(el);return el
}
function army(){
 squad.replaceChildren()
 const positions=[[26,1,35],[50,2,33],[72,0,36],[8,2,35],[93,3,32],[37,10,47],[62,10,46],[83,12,52],[18,12,55],[70,19,68],[28,20,72],[50,24,90]]
 const n=skill===5?members[2]+members[3]:members[type()]
 const active=positions.slice(-Math.max(1,Math.min(n,12)))
 squad.classList.toggle('empty',!n)
 if(skill===5&&n){
   const order=[2,3].flatMap(t=>Array(Math.min(members[t],6)).fill(t))
   if(order.length<active.length)active.splice(0,active.length-order.length)
   active.forEach((p,i)=>p.push(order[i]))
 }
 active.forEach(([x,y,h],i)=>{
   const t=active[i][3]??type()
   const u=create(squad,'unit',sideArt(t))
   u.style.cssText=`width:${h*.82}%;height:${h}%;left:${x-h*.41}%;bottom:${11-y*.62}%;--lag:-${i*.53}s;filter:brightness(${.58+h*.0056})`
   u.dataset.team=t
   if(t===2||t===1||t===4)u.firstElementChild.style.transform='scaleX(-1)'
 })
 $('.count').textContent='× '+n
 $('#teamName').textContent=skill===5?'加减小队':types[type()].name+'小队'
 showLoot(type())
}
function showLoot(t){
 $('#total').innerHTML='<span style="width:21px">'+treasure(t)+'</span>'+Trainer.treasures[t].name+' × '+loot[t]
}
function burst(el,amount=15,confetti=false){
 const [x,y]=point(el)
 for(let i=0;i<amount;i++){
   const a=2*Math.PI*i/amount, d=(.5+Math.random())*Math.min(innerWidth*.16,confetti?255:110)
   const p=create(game,'fx')
   p.style.cssText=`left:${x}px;top:${y}px;width:${5+integer(8)}px;height:${10+integer(13)}px;background:${['#feca58','#fff9dc','#67efc8','#ff8298','#bb93fe'][integer(5)]};border-radius:3px`
   const pos=(r,g)=>`translate(${Math.cos(a)*d*r}px,${Math.sin(a)*d*r+g}px) rotate(${500*r}deg)`
   motion(p,[{transform:pos(0,0)},{transform:pos(.8,-18),opacity:1,offset:.5},{transform:pos(1,confetti?110:12),opacity:0}],confetti?1150:465).then(()=>p.remove())
 }
}
const testSession=navigator.webdriver||['localhost','127.0.0.1','[::1]'].includes(location.hostname)
const sharedHome=!testSession&&location.origin==='https://192.168.0.120:47822'
const progressKey=sharedHome?FamilyMath.cacheKey:testSession?'stackchan.math.test.v1':'stackchan.math.preview.v1'
const family=sharedHome?FamilyMath.client(localStorage,status,()=>{}):null
function status(text){
 $('#sync').textContent=text
 $('#sync').classList.toggle('warn',text.includes('未')||text.includes('需要'))
}
const load=()=>Trainer.decode(family?family.raw():localStorage.getItem(progressKey))
function inventory(s){
 s.groups.forEach((g,i)=>{
   const stock=Trainer.stock(i,g)
   members[i]=stock.buddies
   loot[i]=stock.items
 })
}
function screen(name){
 mode=name;game.dataset.mode=name
 for(const s of ['ready','play','result'])$('#'+s).hidden=s!==name
 $('#swap').hidden=name!=='ready'
 $('#return').hidden=name==='play'
 $('#exit').hidden=name!=='play'
 $('nav').querySelectorAll('button').forEach((el,i)=>{
   el.setAttribute('aria-pressed',i===skill)
   el.disabled=name==='play'||committing
 })
}
const duration=sec=>Math.floor(sec/60)+':'+String(sec%60).padStart(2,'0')
function prepare(next=false){
 run++;clearInterval(alarm)
 waiting=opening=paused=false
 mic.stop()
 const state=load()
 inventory(state)
 if(next)which=(which+1+integer(foes.length-1))%foes.length
 foe=foes[which]
 team=skill===5?(members[3]>members[2]?3:2):skill
 range=state.range
 screen('ready')
 face.setAttribute('class','')
 game.style.setProperty('--light',foe.light)
 $('#enemy').style.setProperty('--halo',foe.color+'42')
 boss.className='';boss.style.opacity=1;boss.innerHTML=monster(which,foe)
 $('#bossName').textContent=foe.name
 $('#hp').replaceChildren()
 army()
 $('#stats').innerHTML=[['题数',foe.n,'题'],['全场限时',duration(foe.full),''],['单题限时',foe.limit,'秒'],['目标正确率',foe.rate,'%']].map(([title,n,u],i)=>`<div class="stat"><div>${icon(symbols[i])}${title}</div><b>${n}</b><small>${u}</small></div>`).join('')
 const risk=Math.min(members[team],foe.loss)
 $('#stakes').innerHTML='<span>胜利 '+(foe.gift?art(team):treasure(team))+' +'+(foe.gift||1)+'</span><span>落败 '+art(team)+(risk?' −'+risk:' 不扣')+'</span><em>全部答完，至少答对 '+foe.need+' 题</em>'
 $('#info').textContent=(skill===0||skill===4?'10':range)+' 以内 · '+(skill===5?types[team].name+'领队 · ':'')+'语音在家中识别'
}
const pause=$('#pause')
const mic=new AnswerMic($('#mic'),(digit,at)=>respond(digit,at))
mic.canAnswer=()=>mode==='play'&&waiting&&!paused&&!draft
mic.wide=()=>skill===5||Trainer.answerLimit({range,today:false},qs[num])>10
mic.onSpeaking=at=>{
 if(at-began>=Math.min(timeLeft,foe.limit*1000))respond('timeout')
 else spokenAt=at
}
mic.onWait=()=>{
 if(!mic.current?.node)opening=true
 else if(spokenAt!==null){
   // A failed recognition must not spend the child's answer budget.
   began=performance.now()
   spokenAt=null
 }
}
mic.onReady=()=>{opening=false;began=performance.now()}
mic.onStop=message=>{
 if(mode==='play'&&!paused&&!committing&&message!=='开麦答题')suspend(message)
 if(opening)began=performance.now()
 if(spokenAt!==null)began+=performance.now()-spokenAt
 spokenAt=null
 opening=false
}
function suspend(reason){
 if(mode!=='play'||paused||committing)return
 paused=true
 $('#resume').disabled=$('#touch').disabled=!waiting
 if(waiting&&began!==null)held=opening?0:Math.max(0,(spokenAt??performance.now())-began)
 else held=0
 mic.stop()
 spokenAt=null
 $('#pause p').textContent=reason
 if(!pause.open)pause.showModal()
}
let held=0
function resume(voice){
 pause.close()
 paused=false
 if(!waiting)return
 began=performance.now()-held
 if(voice){draft='';drawQuestion();startVoice()}
}
$('#resume').onclick=()=>resume(true)
$('#touch').onclick=()=>resume(false)
$('#quit').onclick=()=>{pause.close();prepare()}
pause.oncancel=e=>e.preventDefault()
$('#exit').onclick=()=>suspend('退出本局不结算奖惩和成绩。')
document.addEventListener('visibilitychange',()=>{if(document.hidden)suspend('已暂停，回来后继续。')})
function clock(){
 if(!waiting||document.hidden||paused||opening)return
 const used=(spokenAt??performance.now())-began
 const rest=Math.max(0,foe.limit*1000-used),total=Math.max(0,timeLeft-used)
 const all=duration(Math.ceil(total/1000))
 if($('#all').textContent!==all)$('#all').textContent=all
 const one=Math.ceil(rest/1000)+'s'
 if($('#one').textContent!==one)$('#one').textContent=one
 $('#one').classList.toggle('soon',rest<=1000)
 if(!rest||!total)respond('timeout')
}
function refresh(){
 $('#hp').textContent='剩余 '+(foe.n-num)+' 题'
 $('#total').textContent='答对 '+correct+' / '+foe.need+' 题'
}
function drawQuestion(){
 const q=qs[num]
 problem.className=range===100&&q.t!==0&&q.t!==4?'wide':''
 problem.innerHTML=q.t===0?'<div class="dots">'+('<i></i>'.repeat(q.answer))+'</div>':equation(q,false)
 $('#submit').disabled=true
}
function showQuestion(){
 waiting=true;draft='';spokenAt=null
 $('#resume').disabled=$('#touch').disabled=false
 $('#feedback').className=''
 $('#feedback').textContent=''
 $('#index').textContent=(num+1)+'/'+foe.n
 drawQuestion()
 began=performance.now()
 clock()
 if(!paused)mic.arm()
}
function input(key){
 if(mode!=='play'||!waiting||paused||opening||spokenAt!==null)return
 if(key==='enter'){if(draft)respond(draft);return}
 if(!draft)mic.cancel()
 if(key==='del')draft=draft.slice(0,-1)
 else if(draft.length<3)draft=draft==='0'?key:draft+key
 if(qs[num].t===0)$('#feedback').textContent=draft?'你的答案  '+draft:'一共有几个点？'
 else if(draft)$('#problem .blank').textContent=draft
 else drawQuestion()
 $('#submit').disabled=!draft
 if(!draft)mic.arm()
}
function startVoice(){
 void mic.start()
 if(!mic.current)suspend('无法使用麦克风，可改用键盘。')
}
let battleId
function begin(voice){
 if(mode!=='ready'||committing)return
 qs=Duel.questions(load(),skill,foe.n)
 battleId=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('')
 answers=[]
 num=correct=0
 timeLeft=foe.full*1000
 screen('play')
 refresh()
 $('#info').textContent='只计答题时间'
 showQuestion()
 if(voice)startVoice()
 alarm=setInterval(clock,40)
}
async function respond(value,at=null){
 if(!waiting||mode!=='play'||paused||opening)return
 waiting=false
 const id=run,q=qs[num],budget=Math.min(foe.limit*1000,timeLeft)
 const used=Math.max(0,(at??performance.now())-began)
 const late=value==='timeout'||used>=budget
 const ms=late?budget:Math.min(budget-1,Math.round(used))
 timeLeft-=ms
 mic.cancel()
 spokenAt=null
 const ok=!late&&Number(value)===q.answer
 answers.push({q,ok,ms})
 if(ok)correct++
 num++
 problem.innerHTML=q.t===0?String(q.answer):equation(q,true)
 $('#feedback').className=ok?'ok':'no'
 $('#feedback').textContent=ok?'✓ 答对了':(late?'时间到':'你答了 '+value)+' · 答案是 '+q.answer
 $('#submit').disabled=true
 refresh()
 const done=num===foe.n||timeLeft<=0
 if(done){
   clearInterval(alarm)
   committing=true
   mic.stop()
   $('#exit').disabled=true
   if(!commit())return
 }
 await wait(ok?240:1300)
 if(id!==run)return
 if(done)finish(id)
 else showQuestion()
}
let settled
function commit(){
 try{
   settled=Duel.settle(load(),{id:battleId,skill,which,team,answers,range})
   const raw=Trainer.encode(settled)
   if(family)family.save(raw)
   else localStorage.setItem(progressKey,raw)
   return true
 }catch{
   $('#feedback').textContent='保存失败，请勿刷新。'
   $('#saveAgain').hidden=false
   return false
 }
}
$('#saveAgain').onclick=()=>{
 if(commit()){$('#saveAgain').hidden=true;finish(run)}
}
// Coordinates are measured after the result layout has settled. On phones both
// islands sit above the score. On wide screens pass through the empty prize row.
async function bringHome(t,gift){
 if(reduce||document.hidden)return
 const [left]=point(boss),[right]=point(squad)
 const size=Math.min(130,squad.offsetWidth*.45)
 const feet=squad.getBoundingClientRect().bottom
 const floor=feet-game.getBoundingClientRect().top
 const middle=point($('#prize'))[1]
 const dip=$('#center').getBoundingClientRect().top<feet?Math.max(0,middle+size*.68-floor):0
 const distance=right-left
 const layer=create(game,'delivery')
 layer.setAttribute('aria-hidden','true')
 layer.style.cssText=`left:${left}px;top:${floor}px;font-size:${size}px`
 const step=(x,y=0,s=1)=>({transform:`translate(${x}px,${y}px) scale(${s})`})
 const halfway=step(distance/2,dip)
 const runner=(parent,x)=>{
   const el=create(parent,'runner',sideArt(t))
   el.style.left=x+'em'
   if(t===0)el.firstElementChild.style.transform='scaleX(-1)'
   return el
 }
 const away=gift?[]:[...squad.children].filter(el=>+el.dataset.team===t).slice(-2)
 try{
   if(gift){
     await Promise.all(Array.from({length:gift},(_,i)=>{
       const buddy=runner(layer,0)
       buddy.style.fontSize=i%2?'0.88em':'1em'
       buddy.style.bottom=i%2?'0.07em':'-0.04em'
       return motion(buddy,[
         {...step(0,0,0),offset:0}, {...step(0,-size*.14,1.1),offset:.12},
         {...halfway,offset:.53}, {...step(distance,0),offset:.91},step(distance,0,0)
       ],1200,i*170).then(()=>buddy.remove())
     }))
     return
   }
   const crew=create(layer,'crew')
   const cargo=create(crew,'cargo',treasure(t))
   const pole=create(crew,'pole')
   away.forEach(el=>el.style.visibility='hidden')
   const pair=[runner(crew,-.51),runner(crew,.51)]
   crew.classList.add('outbound')
   await Promise.all([
     motion(cargo,[{scale:'0'},{scale:'1.2'},{scale:'1'}],400),
     ...pair.map((el,i)=>motion(el,[step(distance),halfway,step(0)],780,i*85))
   ])
   crew.classList.remove('outbound')
   crew.classList.add('loaded')
   await Promise.all([
     motion(pole,[{scale:'0 1'},{scale:'1'}],180),
     motion(cargo,[step(0,size*.33),step(0,-size*.07),step(0)],330)
   ])
   await motion(crew,[step(0),halfway,step(distance)],1100)
   crew.style.transform=step(distance).transform
   const [x,y]=point($('#total span')),[cx,cy]=point(cargo)
   await Promise.all([
     motion(cargo,[step(0),step(0,-size*.26,1.12),step(x-cx,y-cy,.25)],390),
     motion(pole,[{opacity:1},{opacity:0}],390)
   ])
 }finally{
   away.forEach(el=>el.style.visibility='')
   layer.remove()
 }
}
async function finish(id){
 clearInterval(alarm)
 const {win,delta}=settled.battles[0]
 const m=foe,t=type(),lost=-delta
 screen('result')
 $('#info').textContent='答题用时 '+duration(Math.ceil(settled.battles[0].ms/1000))
 $('#next').disabled=$('#again').disabled=true
 $('h1').textContent=win?'挑战成功！':'再试一次吧'
 $('h1').style.color=win?'var(--mint)':'#ffb297'
 face.setAttribute('class',win?'good':'oops')
 $('#record').textContent=(num<foe.n?'全场时间到 · ':'')+'答对 '+correct+'/'+foe.n+' 题 · '+Number((correct/foe.n*100).toFixed(1))+'%'
 $('#prize').innerHTML=win?(m.gift?art(t)+types[t].name+' +'+m.gift:treasure(t)+Trainer.treasures[t].name+' +1'):art(t)+(lost?types[t].name+' −'+lost:'没有扣除伙伴')
 $('#prize').style.color=win?'var(--gold)':'#ffacb3'
 $('#prize').style.visibility='hidden'
 $('#hp').replaceChildren()
 boss.className=win?'ouch':'happy'
 if(win){
   showLoot(t)
   game.classList.add('awarding')
   burst(boss,30,true)
   await motion(boss,[{}, {transform:'rotate(-17deg) scale(1.08)'},{transform:'translateY(28%) rotate(62deg) scale(.45)',opacity:.5},{transform:'scale(0)',opacity:0}],770)
   if(id!==run){game.classList.remove('awarding');return}
   boss.style.opacity=0
   $('#bossName').textContent='击败了'+m.name
   try{await bringHome(t,m.gift)}
   catch(error){console.warn('奖励动画已跳过',error)}
   finally{game.classList.remove('awarding')}
   if(id!==run)return
   burst(squad,18,true)

 }else{
   const departing=lost?[...squad.children].filter(el=>+el.dataset.team===t).slice(-lost):[]
   departing.forEach((el,i)=>motion(el,[{}, {transform:'translateY(-20%)'},{transform:'translateY(-60%) scale(0)',opacity:0}],640,i*90).then(()=>el.style.opacity=0))
   await motion(boss,[{}, {transform:'translateY(-20%) rotate(13deg)'},{},{transform:'translateY(-23%) rotate(-14deg)'},{}],850)
   if(id!==run)return

 }
 $('#prize').style.visibility='visible'
 motion($('#prize'),[{scale:'.1'},{scale:'1.25'},{scale:'1'}],485)
 $('#next').disabled=$('#again').disabled=false
 inventory(settled)
 army()
 committing=false
 $('#exit').disabled=false
 screen('result')
 motion(win&&!m.gift?$('#total'):$('.count'),[{scale:'1'},{scale:'1.4',color:'#ffda75'},{scale:'1'}],640)
}
function chooseSkill(i){
 if(mode==='play'||committing)return
 skill=i
 prepare(true)
}
topics.forEach((name,i)=>{
 const btn=document.createElement('button')
 btn.innerHTML=(i===5?icon('M3 6h10M8 1v10m4 6h10'):art(i))+name
 btn.onclick=()=>chooseSkill(i)
 $('nav').append(btn)
})
for(const k of ['1','2','3','4','5','6','7','8','9','0','del','10','enter']){
 const btn=document.createElement('button')
 btn.innerHTML=k==='del'?icon('M9 5h13v14H9l-7-7zM12 9l6 6m0-6-6 6'):k==='enter'?icon('M4 12l5 5L21 5'):k
 if(k==='del'||k==='enter'){
   btn.id=k==='del'?'erase':'submit'
   btn.setAttribute('aria-label',k==='del'?'退格':'确认答案')
 }
 btn.onclick=()=>{if(k==='10'&&waiting)draft='';input(k)}
 $('#keys').append(btn)
}
document.addEventListener('keydown',e=>{
 if(mode!=='play'||paused||e.metaKey||e.ctrlKey)return
 if(/^\d$/.test(e.key))input(e.key)
 if(e.key==='Enter'||e.key==='Backspace'){e.preventDefault();input(e.key==='Enter'?'enter':'del')}
})
$('#swap').onclick=()=>prepare(true)
$('#next').onclick=()=>prepare(true)
$('#again').onclick=()=>prepare()
$('#start').onclick=()=>begin(true)
$('#manual').onclick=()=>begin(false)
$('#start').hidden=$('#resume').hidden=!mic.available
document.querySelectorAll('.scene').forEach((el,i)=>el.insertAdjacentHTML('beforeend',island(i)))
$('#stars').innerHTML=Array.from({length:100},()=>`<i style="left:${Math.random()*100}%;top:${Math.random()*83}%;--l:-${Math.random()*5}s;--d:${integer(3)+1}px;--c:${['#d6d8ed','#a1b2fa','#fff3ba'][integer(3)]}"></i>`).join('')
async function init(){
 try{
   if(family){
     await family.sync()
     if(!family.ready()||family.importing())throw Error('sync')
     window.addEventListener('online',()=>family.sync())
     setInterval(async()=>{
       if(document.hidden||mode==='play'&&!family.pending())return
       const old=family.raw()
       await family.sync()
       if(mode==='ready'&&old!==family.raw())prepare()
     },15000)
   }else status('独立测试存档')
   const state=load()
   skill=state.mixed||state.focus===4?5:state.focus||state.t
   prepare()
   $('#loading').close()
 }catch{$('#loading p').textContent='无法读取学习记录，请检查连接后刷新。'}
}
void init()
