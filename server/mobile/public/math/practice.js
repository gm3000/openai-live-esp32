const {types,question,transition}=Trainer
const $=s=>document.querySelector(s)
const svgDefs=document.querySelector('defs')
// Source coordinates in the supplied 1408 × 1536 illustration. Each view draws
// the same sheet. The leaf or flower pivots where its stem meets the head.
const sprites={
 blue:{
   box:'1129 622 163 311', pivot:[1235,831],
   head:'1115 757 174 174', sprout:.30,
   body:'M1215 822L1225 820L1251 837C1265 857 1260 891 1231 913Q1234 935 1218 920Q1199 923 1183 918Q1174 928 1169 918L1171 915C1149 902 1141 878 1149 855Q1160 821 1215 822Z',
   crown:'M1216 824C1250 813 1277 778 1264 741L1253 719C1237 766 1189 756 1188 721C1164 752 1112 731 1146 698Q1152 692 1168 692C1110 681 1167 633 1192 662C1199 615 1266 619 1242 669C1291 639 1309 704 1260 709L1247 707L1267 739C1286 778 1275 811 1249 839Z'
 },
 snowball:{
   box:'318 49 298 441', pivot:[372,284],
   body:'M356 287L380 274C440 274 473 323 432 377Q438 396 466 384C503 321 608 348 608 419C607 490 493 514 461 441L457 411L441 410Q448 431 437 452L445 464Q448 478 429 465L424 460L402 458L392 468Q378 475 385 462L395 452C377 427 422 388 393 376C354 364 339 326 356 287Z',
   crown:'M359 291C329 233 327 199 359 158Q360 138 379 125C325 134 306 98 343 81Q362 74 386 100C342 41 430 45 425 94C452 66 513 124 450 126C512 151 466 206 425 146C426 182 373 188 361 164C339 204 354 248 386 277Z'
 },
 stone:{
   box:'49 149 240 328', pivot:[199,285],
   head:'50 203 274 274', sprout:.54,
   body:'M89 391L117 319Q150 282 179 285L205 283Q231 286 247 301L257 305L279 382Q282 391 270 407L274 423Q286 433 274 434L265 419C258 429 243 444 218 454Q229 473 213 469L207 460Q175 471 145 454Q136 470 130 462L135 451Q103 429 89 391Z',
   crown:'M186 288Q205 221 178 178L168 177Q153 202 125 211Q82 217 57 243C60 163 110 142 158 165Q183 163 182 178C199 192 212 245 213 285Z'
 },
 red:{
   box:'841 115 218 327', pivot:[875,266],
   head:'821 204 156 156', sprout:.36,
   chin:'M839 253H947V331Q918 354 895 355Q864 356 839 322Z',
   body:'M862 266L888 260C953 261 958 338 906 355Q919 360 935 344Q948 335 948 348L934 357Q919 370 917 370C920 389 925 407 910 419Q923 438 911 436L900 423L887 423L877 434Q862 438 874 419C850 392 899 364 877 351C843 333 838 295 862 266Z',
   crown:'M863 269C856 230 877 184 912 163Q937 124 966 122C1010 116 1029 152 1050 160C1013 158 992 188 949 169Q925 160 914 162C882 192 876 222 888 264Z'
 },
 wave:{
   box:'473 563 174 217', pivot:[575,621],
   body:'M568 621L587 613Q630 612 641 640Q647 672 621 693L631 687Q642 677 640 691L619 710Q619 750 608 761Q622 780 601 768L593 761L588 771Q581 776 579 763Q553 777 570 760Q577 757 579 749C570 730 599 704 585 695C559 683 544 648 568 621Z',
   crown:'M568 627Q563 594 550 581C520 642 505 600 480 620Q492 554 550 580Q574 589 592 616Z'
 },
 violet:{
   box:'905 1065 467 397', pivot:[1139,1222],
   head:'1023 1140 228 228', sprout:.42,
   chin:'M1033 1190H1240L1226 1272Q1202 1281 1208 1320L1196 1350Q1154 1373 1117 1356L1052 1326Z',
   body:'M1119 1220L1156 1217L1179 1222Q1190 1193 1201 1194Q1208 1196 1197 1202Q1187 1208 1184 1224L1205 1235Q1222 1211 1230 1219Q1234 1222 1225 1223Q1216 1223 1208 1238Q1223 1250 1226 1283L1236 1278L1246 1281Q1246 1252 1276 1264Q1291 1243 1304 1259Q1318 1247 1324 1270Q1330 1263 1342 1272Q1359 1262 1352 1287Q1372 1294 1353 1323Q1376 1342 1341 1353Q1352 1370 1326 1378Q1321 1394 1295 1394Q1292 1406 1271 1396Q1249 1399 1230 1382L1209 1389Q1212 1416 1189 1435L1194 1449Q1198 1461 1188 1454L1172 1438L1146 1437Q1123 1461 1123 1448L1130 1435C1107 1412 1112 1385 1126 1357Q1052 1337 1077 1263Q1065 1248 1046 1254Q1036 1251 1047 1248Q1065 1246 1079 1258L1097 1237Q1080 1214 1064 1212Q1054 1203 1070 1207Q1090 1216 1100 1233Z M1193 1351L1206 1340L1219 1371L1203 1368Z',
   crown:'M1123 1225C1124 1184 1107 1141 1068 1110Q1055 1100 1042 1110Q1008 1135 974 1127Q937 1124 916 1140Q954 1036 1071 1107Q1141 1147 1155 1223Z'
 },
 yellow:{
   box:'1099 129 297 315', pivot:[1189,269],
   head:'1094 202 165 165', sprout:.32,
   chin:'M1097 252H1253V337L1210 355Q1179 366 1144 350L1097 322Z',
   body:'M1173 262L1205 267Q1221 276 1225 297L1245 296Q1233 331 1207 337L1190 357Q1191 368 1201 390Q1207 407 1196 421Q1210 440 1195 436L1186 425L1176 425L1166 436Q1150 439 1165 421C1138 397 1167 366 1158 357Q1141 349 1131 330Q1110 323 1105 291L1128 297Q1140 270 1173 262Z',
   crown:'M1171 266Q1202 212 1252 184C1269 180 1272 148 1307 140C1336 129 1361 147 1386 164C1358 167 1340 197 1296 189Q1263 181 1254 185Q1219 217 1204 272Z'
 }
}

// Front badge, left arrival and right arrival. A single drawing can face both ways.
const teams=[
 ['blue','snowball','blue'],
 ['stone','stone','stone'],
 ['red','red','wave'],
 ['violet','violet','violet'],
 ['yellow','yellow','yellow']
]
for(const [key,s] of Object.entries(sprites)){
 const parts=['body','crown']
 if(s.chin)parts.push('chin')
 svgDefs.insertAdjacentHTML('beforeend',parts.map(part=>
   `<clipPath id="${key}-${part}"><path clip-rule="evenodd" d="${s[part]}"/></clipPath>`
 ).join(''))
}

function art(t,left=null){
 const icon=left===null
 const key=teams[t][icon?0:left?1:2], s=sprites[key]
 const [x,y]=s.pivot, zoom=icon?s.sprout:1
 const flip=!icon && (left?key==='yellow':['stone','wave','violet'].includes(key))
 const layer=part=>`<g clip-path="url(#${key}-${part})"><use href="#sheet"/></g>`
 const face=icon&&s.chin?`<g clip-path="url(#${key}-chin)">${layer('body')}</g>`:layer('body')
 return `<svg viewBox="${icon?s.head:s.box}" preserveAspectRatio="xMidYMid meet" aria-hidden="true" ${flip?'style="transform:scaleX(-1)"':''}>
    ${face}
    <g transform="translate(${x} ${y}) scale(${zoom}) translate(${-x} ${-y})">
      <g class="crown" style="transform-origin:${x}px ${y}px">${layer('crown')}</g>
    </g>
  </svg>`
}

const stage=$('#stage'), apple=$('#apple')
const reduceMotion=matchMedia('(prefers-reduced-motion: reduce)')
const prompts=['数圆点','分与合','练加法','练减法','凑十']
const progressKey='stackchan.math.v1'
let savedRaw=null, locked=false, hideTimer, hintTimer, since=null
function temporary(){
  $('#temporary').hidden=false
  $('#location').textContent='本次练习暂时无法保存'
}
function loadProgress(){
  try{
    savedRaw=localStorage.getItem(progressKey)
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
   if(localStorage.getItem(progressKey)===savedRaw)return
 }catch{temporary();return}
 mic.stop()
 state=loadProgress()
 badges.forEach((_,i)=>updateCount(i,state.groups[i].count))
 draw()
 if($('#journal').open)showReport(state)
}
function saveProgress(next){
 if(!$('#temporary').hidden)return true
 try{
   if(localStorage.getItem(progressKey)!==savedRaw){
     reloadProgress()
     return false
   }
   const data=Trainer.encode(next)
   if(data!==savedRaw)localStorage.setItem(progressKey,data)
   savedRaw=data
 }catch{temporary()}
 return true
}
window.addEventListener('storage',event=>{
 if(event.key===progressKey||event.key===null)reloadProgress()
})
window.addEventListener('pageshow',reloadProgress)
document.addEventListener('visibilitychange',()=>{
 if(document.hidden)mic.onWait()
 else {reloadProgress();if(state.tab==='intro')select(state.t)}
})
mic.canAnswer=()=>!locked&&state.tab==='play'&&!draft
mic.wide=()=>Trainer.answerLimit(state)>10
if(!mic.available){
 $('#manual').hidden=$('#home').hidden=$('#start svg').hidden=true
 $('#privacy').textContent='本地预览 · 点数字回答'
}
$('#roster').innerHTML=types.map((type,i)=>
 '<button class="buddy" title="'+type.skill+' · '+type.name+'">'+art(i)+'<span>0</span></button>'
).join('')
const badges=[...document.querySelectorAll('.buddy')]
function updateCount(i,num){
 const badge=badges[i], type=types[i]
 const counter=badge.querySelector('span')
 counter.classList.toggle('long',num>=100)
 counter.textContent=num
 badge.setAttribute('aria-label',type.skill+'，'+type.name+' '+num+' 只')
}
const rangeSelect=$('#range'),dailyButton=$('#daily')
const dailyNames=['数感热身','口算练习','巩固一下']
function todayInfo(){
 return state.daily?.day===Trainer.day(Date.now())?state.daily:null
}
function select(t){
 const info=todayInfo(),done=info?.round||0
 const daily=state.today&&done<3
 const playing=state.tab==='play'
 const focus=playing?question(state).t:daily?-1:state.focus||t
 badges.forEach((badge,i)=>badge.setAttribute('aria-pressed',state.mixed&&!playing?i===2||i===3:i===focus))
 const group=daily?info:state.mixed||state.focus?Trainer.current(state):Trainer.single(state)
 const name=daily?dailyNames[done]:state.mixed?'练加减':state.focus===2?'进位加':state.focus===3?'退位减':prompts[t]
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
 select(state.t)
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
function equation(q,solved){
 const strokes={
  '+':'M10 40H60M35 15V65','−':'M10 40H60','=':'M10 26H60M10 54H60',
  '?':'M11 20C12 -4 60 -3 59 20C58 37 35 33 35 50M35 73V73.2'
 }
 return q.expression.map(n=>{
   if(typeof n==='number')return '<span>'+n+'</span>'
   const mark='<svg viewBox="0 -5 70 90" aria-hidden="true"><path d="'+strokes[n]+'"/></svg>'
   return n==='?'?'<span class="blank">'+(solved?q.answer:mark)+'</span>':mark
 }).join('')
}
function multi(){
 return state.mixed||Trainer.answerLimit(state)>10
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
   middle.setAttribute('aria-label','完成 '+progress+' 题，共 5 题')
   middle.innerHTML=Array.from({length:5},(_,i)=>
     '<i class="'+(i<progress?'done':i===progress?'now':'')+'"></i>').join('')
 }
}
function draw(){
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
 showReport(state)
 $('#journal').showModal()
 $('#journal').scrollTop=0
}
$('#dismiss').onclick=()=>$('#journal').close()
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
 const x=cx+offset*size*1.04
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
 updateCount(t,state.groups[t].count-total+i+1)
 target.animate([{transform:'scale(1)'},{transform:'scale(1.38) rotate(9deg)'},{transform:'scale(1)'}],{duration:245})
 await counter.animate([{transform:'translateY(4px)',color:'var(--mint)'},
   {transform:'translateY(-5px) scale(1.35)',color:'var(--mint)'},{transform:'translateY(0)'}],
   {duration:255,easing:'ease-out'}).finished
}
async function collect(){
 const {earnedBy:t,reward,groups}=state
 stage.className='joining'
 $('#play').hidden=true
 $('#launch').hidden=false
 if(!reduceMotion.matches){
   await Promise.all(Array.from({length:reward},(_,i)=>arrive(i,t,reward)))
 }
 updateCount(t,groups[t].count)
 $('#notice').textContent=reward+' 只'+types[t].name+'加入，现在有 '+groups[t].count+' 只'
 await wait(250)
 state=transition(state,'back')
 draw()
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
 const next=transition(state,digit,elapsed)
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
 await wait(next.effect==='happy'?350:next.effect==='solved'?520:650)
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
