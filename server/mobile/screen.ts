import * as core from './interaction.mjs'
const kinds='face story number quiz choices score progress card math answer guess try reset'.split(' ')
import {narrate,resetFace} from './face'
const card=document.querySelector<HTMLElement>("#card")!,face=document.querySelector<HTMLCanvasElement>("#face")!
let expiry=0,secret:number|undefined,attempt=0
const watch=document.querySelector<HTMLButtonElement>('#watch')!
const panel=document.querySelector<HTMLElement>('#watch-panel')!
const elapsed=document.querySelector<HTMLElement>('#elapsed')!
const title=document.querySelector<HTMLElement>('#watch-title')!
const controls=document.querySelector<HTMLElement>('#app-actions')!
const bar=document.querySelector<HTMLProgressElement>('#app-progress')!
const page=Array.from(crypto.getRandomValues(new Uint8Array(12)),n=>n.toString(16).padStart(2,'0')).join('')
let serial=0, mode='', origin=0, base=0, until=0, syncAt=0
export const watchActive=()=>mode==='up'
export const timerActive=()=>!!mode
export function closeApp(){
  panel.hidden=true
  if(card.hidden)face.hidden=false
  mode='';until=0
  watch.setAttribute('aria-label','开始计时')
  watch.classList.remove('running')
  watch.querySelector('span')!.textContent='计时'
}
function paint(){
  if(panel.hidden)return
  if(until&&Date.now()>=until){closeApp();return}
  if(!mode)return
  const age=Date.now()-origin
  const left=mode==='up'?base+age:mode==='down'?base-age:base
  if(mode==='down'&&left<=0){
    if(left<=-5000){closeApp();return}
    elapsed.classList.remove('clock');elapsed.textContent='时间到';controls.hidden=true;return
  }
  const ds=mode==='up'?Math.floor(left/100):core.sc_seconds(left)*10
  const part=(n:number)=>String(Math.floor(n)).padStart(2,'0')
  elapsed.textContent=[part(ds/36000),part(ds/600%60),part(ds/10%60)].join(':')+'.'+ds%10
}
type Request={op:string,value?:number,rev?:number}
let observing=false
export function online(ok:boolean){
  observing=ok
  if(ok)void app({op:'sync'})
  else closeApp()
}
let queue=Promise.resolve()
export function app(req:Request){
  const task=queue.then(()=>send(req))
  queue=task.then(()=>{},()=>{})
  return task
}
async function send(req:Request){
  const id=++serial
  const body=JSON.stringify({...req,page,id,v:1,caps:7})
  for(let i=0;i<2;i++){
    try{
      const controller=new AbortController()
      const timeout=setTimeout(()=>controller.abort(),1500)
      const reply=await fetch('/ui',{method:'POST',body,headers:{'Content-Type':'application/json'},signal:controller.signal})
      clearTimeout(timeout)
      if(!reply.ok)break
      const v=await reply.json()
      if(v.v!==1||v.id!==id)break
      syncAt=Date.now()+(v.title?15000:1000*(v.poll||30))
      if(!v.title)closeApp()
      else{
        hide()
        panel.hidden=false;face.hidden=true
        mode=v.mode;origin=Date.now();base=v.ms;until=mode?0:origin+v.ttl
        graphic(v)
        title.textContent=v.title;elapsed.textContent=v.body
        elapsed.classList.toggle('clock',!!mode)
        elapsed.classList.toggle('text',!mode&&Array.from(v.body).length>5)
        bar.hidden=!(v.progress>=0);bar.value=v.progress??0
        controls.hidden=false
        controls.replaceChildren(...v.buttons.map((name:string,value:number)=>{
          const b=document.createElement('button')
          b.textContent=name
          b.onclick=()=>void app({op:'tap',value,rev:v.rev})
          return b
        }))
        watch.setAttribute('aria-label',watchActive()?'停止计时':'开始计时')
        watch.classList.toggle('running',watchActive())
        watch.querySelector('span')!.textContent=watchActive()?'停止':'计时'
        paint()
      }
      const m=/elapsed_ms=(\d+)/.exec(v.result)
      return {result:v.result,stopwatch:/stopwatch=(\w+)/.exec(v.result)?.[1],elapsed_ms:m?Number(m[1]):undefined}
    }catch{ /* Retry the same id once. */ }
  }
  syncAt=Date.now()+4000
  document.querySelector('#caption')!.textContent='应用连接中断，请稍后重试'
  return {error:'unconfirmed'}
}
setInterval(()=>{
  paint()
  if(observing&&Date.now()>=syncAt&&!document.hidden&&card.hidden){
    syncAt=Date.now()+15000
    void app({op:'sync'})
  }
},100)
function draw(title:string,text:string,large=false,value?:number){
  card.querySelector('b')!.textContent=title
  card.querySelector('strong')!.textContent=text
  card.classList.toggle("large",large)
  const bar=card.querySelector("progress")!
  bar.hidden=value===undefined;bar.value=value??0
  card.hidden=false;face.hidden=true
}
export function dismiss(){
  hide();secret=undefined
  if(!timerActive())closeApp()
}
card.onclick=dismiss
function hide(){card.hidden=true;face.hidden=!panel.hidden;expiry=0}
export function endGame(){
  resetFace();dismiss();attempt=0
}
setInterval(()=>{if(expiry&&Date.now()>=expiry)dismiss()},250)
export function stage({op,title,text,value:v}:{op:string,title:string,text:string,value:number}){
  if(timerActive())return {error:"timer active"}
  closeApp()
  if(typeof title!=="string"||typeof text!=="string"||!Number.isInteger(v))throw Error()
  if(op==="story"){dismiss();narrate(title,v,text);return {queued:true}}
  if(op==="face"||op==="reset"){dismiss();resetFace();if(op==="reset")endGame();return {ok:true}}
  const until=(waiting:boolean)=>Date.now()+core.sc_panel_ms(kinds.indexOf(op),v,waiting)
  if(op==="try"){
    if(secret===undefined||v<1||v>100)throw Error()
    const result=["小了","猜对了","大了"][core.sc_compare(v,secret)+1]
    expiry=until(v!==secret)
    if(v===secret)secret=undefined
    draw(result,"第 "+(++attempt)+" 次　"+v);return {result,attempt}
  }
  secret=undefined
  if(op==="guess"){attempt=0;secret=1+Math.floor(Math.random()*100);draw("猜数字","1 到 100")}
  else if(op==="number")draw(title,String(v),true)
  else if(op==="progress"&&v>=0&&v<=100)draw(title,v+"%",true,v)
  else if(["card","quiz","choices"].includes(op))draw(title.slice(0,16),text.slice(0,32))
  else throw Error()
  expiry=until(secret!==undefined)
  return {ok:true}
}
function graphic(v:{image?:number[],bars?:number[]}){
  const canvas=document.querySelector<HTMLCanvasElement>('#trend')!
  canvas.hidden=!v.image?.length&&!v.bars?.length
  if(canvas.hidden)return
  const ctx=canvas.getContext('2d')!
  ctx.clearRect(0,0,192,32)
  ctx.fillStyle='#ffcb66'
  const base=v.bars?0:80
  for(const [y,row] of (v.image||[]).entries())
    for(let x=0;x<16;x++)if(row&(32768>>x))ctx.fillRect(base+x*2,y*2,2,2)
  const peak=Math.max(1,...(v.bars||[]))
  for(const [i,n] of (v.bars||[]).entries()){
    const h=2+Math.round(n*30/peak)
    ctx.fillStyle=i===6?'#ffcb66':'#63edc6'
    ctx.fillRect(54+i*20,32-h,14,h)
  }
}
