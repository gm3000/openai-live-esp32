import {relayMode,routeStatus,reportRoute,monitorAudio,hasRelay,waitForCandidates} from './route'
import {animate,sample,pose,interrupt} from "./face"
import {online,app,stage,endGame,timerActive,dismiss,watchActive} from "./screen"
const byId=(id:string)=>document.getElementById(id)!
const btn=(id:string)=>byId(id) as HTMLButtonElement
const call=btn('call'), mute=btn('mute'), cc=btn('cc'), remote=byId('remote') as HTMLAudioElement
const pair=byId('pair') as HTMLFormElement, pin=byId('pin') as HTMLInputElement
const state=byId('state'),caption=byId('caption'),menu=document.querySelector('dialog')!
let current:Call|undefined,paired=false
const background=byId("background") as HTMLSelectElement
const keepCall=()=>background.value==="keep"
try{if(localStorage.getItem("keep-live")==="yes")background.value="keep"}catch{}
background.onchange=()=>{
  try{localStorage.setItem("keep-live",keepCall()?"yes":"no")}catch{}
}

type Call={pc:RTCPeerConnection,dc:RTCDataChannel,ctx:AudioContext,session:string,mic?:MediaStream,
 analyser?:AnalyserNode,timeout?:number,abort:AbortController,live:boolean,standby:boolean,muted:boolean,blocked:boolean}
function ready(ok:boolean){
  if(!ok){
    background.value="end"
    try{localStorage.removeItem("keep-live")}catch{}
  }
  btn('watch').hidden=!ok
  online(ok);paired=ok;pair.hidden=ok;byId('bottom').hidden=!ok;call.disabled=!ok
  byId('settings').hidden=!ok;state.textContent=ok?'就绪':'家庭配对'
}
async function post(path:string,body:object,signal?:AbortSignal){
  const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),signal,keepalive:path==="/close"})
  if(!r.ok)throw Error(String(r.status))
  return r.json()
}
pair.onsubmit=async e=>{
  e.preventDefault()
  const submit=pair.querySelector('button')!
  submit.disabled=true
  try{await post("/pair",{code:pin.value});pin.value="";ready(true)}
  catch(err){byId('error').textContent=String(err).includes("429")?"请五分钟后再试":"配对失败，请检查配对码和网络"}
  finally{submit.disabled=false}
}
let previewUntil=0
function stopPreview(){
  if(!previewUntil)return
  previewUntil=0
  endGame()
  caption.textContent=""
  state.textContent="就绪"
}
btn('watch').onclick=()=>{
  stopPreview()
  void app({op:watchActive()?'watch_stop':'watch_start'})
}
byId('settings').onclick=()=>{
  byId('preview').hidden=!paired||!!current||timerActive()
  btn('practice').disabled=!paired||!!current||timerActive()||watchActive()
  btn('practice').textContent=current?'挂断后可练口算':timerActive()||watchActive()?'结束计时后可练口算':'口算练习'
  menu.showModal()
}
btn('practice').onclick=()=>{
  if(paired&&!current&&!timerActive()&&!watchActive())location.assign('/math/')
}
btn('play-preview').onclick=()=>{
  if(current||!paired||timerActive())return
  stopPreview()
  menu.close()
  const demo=(byId('scene') as HTMLSelectElement).value
  const ms=demo==='story'?16000:demo==='pose'?19000:5200
  previewUntil=performance.now()+ms
  state.textContent="本地预览"
  caption.textContent="轻点脸部结束 · 未开麦"
  if(demo==='story')stage({op:'story',title:'Curious,Surprise,Happy,Thinking,Happy',text:'hello,sway',value:16})
  else if(demo==='pose')pose("Surprise","nod",4000,.95,"Happy",15)
  else stage({op:'number',title:'幸运数字',text:'',value:88})
}
btn('back').onclick=()=>menu.close()
btn('clear').onclick=()=>{void app({op:watchActive()?'watch_stop':'cancel'});menu.close()}
btn('apps').onclick=()=>{stopPreview();menu.close();void app({op:'menu'})}
btn('logout').onclick=async()=>{
  finish();menu.close()
  try{await post("/logout",{});ready(false)}catch{caption.textContent="解除失败，请重试"}
}
function finish(reason=""){
  const c=current;current=undefined;routeStatus()
  if(c){
    void app({op:"hangup"})
    try{if(c.dc.readyState==="open")c.dc.send(JSON.stringify({type:"session.close",event_id:"end_"+Date.now()}))}catch{/* Already disconnected. */}
    c.mic?.getTracks().forEach(t=>t.stop())
    remote.pause();remote.srcObject=null
    clearTimeout(c.timeout);c.abort.abort();c.pc.close();void c.ctx.close()
    if(c.session)void post("/close",{session:c.session}).catch(()=>{})
  }
  document.body.className="";mute.hidden=cc.hidden=true
  state.textContent=paired?"就绪":"家庭配对";caption.hidden=false;caption.textContent=reason
  call.querySelector("span")!.textContent="开始对话";endGame()
}
function events(c:Call){
  type Tool={name:string,arguments:string,call_id:string}
  const pending=new Map<string,Tool[]>(),seen=new Set<string>()
  let turn="",lastDelta=0,seq=0
  function send(value:object){
    if(c===current&&c.dc.readyState==="open")c.dc.send(JSON.stringify({...value,event_id:"web_"+(++seq)}))
  }
  async function invoke(item:Tool,id:string){
    const a=JSON.parse(item.arguments)
    switch(item.name){
      case "set_expression":pose(a.emotion,a.gesture,a.duration_ms,a.intensity,a.next_emotion,a.carry_seconds);return {ok:true}
      case "stage":
        if(['story','guess','try'].includes(a.op))return stage(a)
        return app(a)
      case "countdown":return app(a)
      case "clock":return {time:new Date().toLocaleString("zh-CN",{timeZone:"Asia/Shanghai"})}
      case "host_home":return post('/home',{session:c.session,call:item.call_id,delegation:id,args:item.arguments},c.abort.signal)
      default:throw Error()
    }
  }
  c.dc.onmessage=async msg=>{
    if(current!==c)return
    let e
    try{e=JSON.parse(msg.data)}catch{return}
    const t=e.type
    if(t==="session.started"){
      if(!c.live)monitorAudio(c.pc,c.abort.signal)
      void reportRoute(c.pc,c.abort.signal)
      c.live=true;clearTimeout(c.timeout);document.body.classList.add('live')
      caption.textContent="你好，我在听";mute.hidden=cc.hidden=false
    }
    if(t==="session.closed"||t==="error"||t==="session.error"){finish(t==="session.closed"?"通话已结束":"会话异常，请重新连接");return}
    if(t==="session.paused"){c.standby=true;dismiss()}
    if(t==="session.resumed")c.standby=false
    if((t==="session.input_transcript.delta"||t==="session.output_transcript.delta")&&typeof e.delta==="string"){
      c.standby=false
      const now=performance.now()
      if(t!==turn||now-lastDelta>1800)caption.textContent=""
      if(t==="session.input_transcript.delta"&&t!==turn&&/[\p{Letter}\p{Number}]/u.test(e.delta))interrupt()
      turn=t;lastDelta=now
      caption.textContent=((caption.textContent||"")+e.delta).slice(-100)
      caption.scrollTop=caption.scrollHeight
    }
    if(t!=="response.event")return
    const sub=e.event,id=e.delegation_id
    if(!sub||typeof id!=="string")return
    if(sub.type==="response.output_item.done"&&sub.item?.type==="function_call"){
      const item:Tool=sub.item
      if(!seen.has(item.call_id)){
        seen.add(item.call_id)
        pending.set(id,[...(pending.get(id)??[]),item])
      }
    }
    if(["response.failed","response.cancelled","response.incomplete"].includes(sub.type))pending.delete(id)
    if(sub.type==="response.completed"&&pending.has(id)){
      const items=pending.get(id)!;pending.delete(id)
      for(const item of items){
        if(current!==c)return
        let result
        try{result=await invoke(item,id)}catch{result={error:"unavailable"}}
        send({type:"response.item.create",item:{type:"function_call_output",call_id:item.call_id,output:JSON.stringify(result)}})
      }
      send({type:"response.create"})
    }
  }
  c.dc.onclose=()=>{if(current===c)finish("通话已断开")}
}
async function start(){
  stopPreview()
  if(!navigator.mediaDevices||!window.RTCPeerConnection){caption.textContent="请用 Safari 打开可信 HTTPS 网页";return}
  const relay=relayMode()
  const pc=new RTCPeerConnection({iceTransportPolicy:relay?'relay':'all'}),ctx=new AudioContext()
  routeStatus(true,'正在连接，挂断后可切换。')
  const c:Call={pc,ctx,session:"",dc:pc.createDataChannel("oai-events"),abort:new AbortController(),
                live:false,standby:false,blocked:false,muted:false}
  current=c;events(c)
  state.textContent="正在连接";caption.textContent="请允许使用麦克风"
  document.body.className="talk";call.querySelector("span")!.textContent="挂断"
  mute.setAttribute('aria-pressed','false');cc.setAttribute('aria-pressed','true')
  c.timeout=window.setTimeout(()=>{if(current===c)finish(relay?"中继超时，请检查 Mac mini 或改用直连":"连接超时，请检查家庭网络")},35000)
  try{
    void ctx.resume().catch(()=>{})
    const mic=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true},video:false})
    if(current!==c){mic.getTracks().forEach(t=>t.stop());return}
    c.mic=mic;caption.textContent="正在接通小苹果"
    let grant: string | undefined
    if(relay){
      caption.textContent="正在连接 Mac mini 中继"
      const ice=await post('/turn',{},c.abort.signal)
      if(current!==c)return
      grant=ice.username
      pc.setConfiguration({iceTransportPolicy:'relay',iceServers:[ice]})
    }
    for(const track of mic.getAudioTracks()){
      track.onended=()=>{if(current===c)finish("麦克风已断开")}
      pc.addTrack(track,mic)
    }
    pc.ontrack=ev=>{
      if(current!==c)return
      const stream=new MediaStream([ev.track])
      remote.srcObject=stream
      void remote.play().catch(()=>{c.blocked=true;caption.textContent="轻点脸部恢复声音"})
      const analyser=ctx.createAnalyser();analyser.fftSize=512
      ctx.createMediaStreamSource(stream).connect(analyser);c.analyser=analyser
    }
    pc.onconnectionstatechange=()=>{
      if(current===c&&["failed","closed"].includes(pc.connectionState))finish(relay?"中继连接失败，请检查 Mac mini 或改用直连":"网络已断开")
    }
    await pc.setLocalDescription(await pc.createOffer())
    await waitForCandidates(pc,relay,c.abort.signal)
    if(current!==c)return
    const sdp=pc.localDescription!.sdp
    if(relay&&!hasRelay(sdp)){finish("未获得中继地址，请检查家庭网络或改用直连");return}
    const answer=await post("/offer",{sdp,grant},c.abort.signal)
    if(current!==c)return
    c.session=answer.session
    await pc.setRemoteDescription({type:"answer",sdp:answer.sdp})
  }catch(e){
    if(current!==c)return
    finish(e instanceof DOMException&&e.name==="NotAllowedError"?"请在 Safari 网站设置中允许麦克风":String(e).includes('429')?"连接过于频繁，请稍后再试":relay?"中继不可用，请检查 Mac mini 或改用直连":"未能接通，请检查网络后重试")
    if(String(e).includes("401"))ready(false)
  }
}
call.onclick=()=>{if(current)finish();else void start().catch(()=>finish("无法启动音频，请重新打开页面"))}
mute.onclick=()=>{
  if(!current)return
  current.muted=!current.muted
  for(const t of current.mic?.getTracks()??[])t.enabled=!current.muted
  mute.setAttribute("aria-pressed",String(current.muted))
}
cc.onclick=()=>{caption.hidden=!caption.hidden;cc.setAttribute("aria-pressed",String(!caption.hidden))}
function resumeAudio(c:Call){
  // Never request a new microphone or change the user's mute state on return.
  void c.ctx.resume().catch(()=>{})
  if(!remote.srcObject)return
  void remote.play().then(()=>{if(current===c)c.blocked=false}).catch(()=>{
    if(current===c&&!document.hidden)c.blocked=true
  })
}
byId('stage').onclick=()=>{
  stopPreview()
  if(current)resumeAudio(current)
}
window.addEventListener("pagehide",()=>finish())
document.addEventListener("visibilitychange",()=>{
  const c=current
  if(!c)return
  if(document.hidden){
    if(!keepCall()||!c.live)finish("已结束通话")
    return
  }
  if(!c.live)return
  if(c.dc.readyState==="closed"||["failed","closed"].includes(c.pc.connectionState)||
      c.mic?.getAudioTracks().some(t=>t.readyState==="ended")){
    finish("通话已中断，请重新开始")
    return
  }
  resumeAudio(c)
})
function draw(now:number){
  const c=current,level=sample(c?.analyser)
  if(c?.live){
    const micPaused=!c.muted&&c.mic?.getAudioTracks().some(t=>t.muted)
    const label=c.blocked?"轻点脸部恢复声音":c.muted?"已静音":micPaused?"麦克风暂停":level>.05?"说话中":c.standby?"待机 · 说你好唤醒":"聆听中"
    const display=keepCall()&&!c.blocked?label+" · 可后台":label
    if(state.textContent!==display)state.textContent=display
  }
  if(previewUntil&&now>=previewUntil)stopPreview()
  animate(now,previewUntil ? .22+.14*Math.sin(now/85):level);requestAnimationFrame(draw)
}
requestAnimationFrame(draw)
fetch('/status').then(r=>r.json()).then(info=>ready(info.ready)).catch(()=>{state.textContent="请检查家庭网络并刷新"})
