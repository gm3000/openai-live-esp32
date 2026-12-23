import * as core from './interaction.mjs'
const kinds='face story number quiz choices score progress card math answer guess try reset'.split(' ')
import {narrate,resetFace} from './face'
const card=document.querySelector<HTMLElement>("#card")!,face=document.querySelector("canvas")!
let pausedMs=0,deadline=0,remain=0,expiry=0,expected:number|undefined,secret:number|undefined,score=0,rounds=0,attempt=0
function draw(title:string,text:string,large=false,value?:number){
  card.querySelector('b')!.textContent=title
  card.querySelector('strong')!.textContent=text
  card.classList.toggle("large",large)
  const bar=card.querySelector("progress")!
  bar.hidden=value===undefined;bar.value=value??0
  card.hidden=false;face.hidden=true
}
export function dismiss(){
  if(!remain){hide();expected=secret=undefined}
}
card.onclick=dismiss
function hide(){card.hidden=true;face.hidden=false;expiry=0}
export function clearTimer(){deadline=remain=0;hide()}
export function endGame(){
  resetFace();expected=secret=undefined;score=rounds=attempt=0
  if(!remain)hide()
}
function tick(){
  if(deadline){
    const left=deadline-Date.now()
    remain=core.sc_seconds(Math.max(-5000,left))
    if(remain<0){clearTimer();return}
    if(!remain){expiry=deadline+5000;deadline=0;draw("倒计时","时间到")}
  }
  if(remain)draw(deadline?"倒计时":"已暂停",String(Math.floor(remain/60)).padStart(2,'0')+":"+String(remain%60).padStart(2,'0'),true)
  if(expiry&&Date.now()>expiry){hide();expected=secret=undefined}
}
setInterval(tick,300)
export function timer(op:string,seconds:number){
  tick()
  if(op==="start"&&!remain&&Number.isInteger(seconds)&&seconds>=1&&seconds<6000){
    endGame();expiry=0;deadline=Date.now()+seconds*1000
  }else if(op==="cancel")clearTimer()
  else if(op==="pause"&&deadline){pausedMs=Math.max(1,deadline-Date.now());deadline=0}
  else if(op==="resume"&&remain&&!deadline)deadline=Date.now()+pausedMs
  else if(op!=="status")throw Error()
  tick();return {seconds:remain,running:!!deadline}
}
export function stage({op,title,text,value:v}:{op:string,title:string,text:string,value:number}){
  if(remain)return {error:"timer active"}
  if(typeof title!=="string"||typeof text!=="string"||!Number.isInteger(v))throw Error()
  if(op==="story"){dismiss();narrate(title,v,text);return {queued:true}}
  if(op==="face"||op==="reset"){dismiss();resetFace();if(op==="reset")endGame();return {ok:true}}
  const until=(waiting:boolean)=>Date.now()+core.sc_panel_ms(kinds.indexOf(op),v,waiting)
  if(op==="answer"){
    if(expected===undefined)throw Error()
    expiry=until(false)
    const answer=expected;expected=undefined;rounds++;score=core.sc_points(score,v,answer)
    draw(v===answer?"答对了":"再接再厉","答案 "+answer+"　得分 "+score+"/"+rounds)
    return {correct:v===answer,answer,score,rounds}
  }
  if(op==="try"){
    if(secret===undefined||v<1||v>100)throw Error()
    const result=["小了","猜对了","大了"][core.sc_compare(v,secret)+1]
    expiry=until(v!==secret)
    if(v===secret)secret=undefined
    draw(result,"第 "+(++attempt)+" 次　"+v);return {result,attempt}
  }
  secret=expected=undefined
  if(op==="guess"){attempt=0;secret=1+Math.floor(Math.random()*100);draw("猜数字","1 到 100")}
  else if(op==="math"){
    const m=title.match(/^\s*(\d{1,2})\s*([+-])\s*(\d{1,2})\s*(?:=\s*\??)?\s*$/)
    if(!m)throw Error()
    expected=core.sc_math(Number(m[1]),Number(m[3]),m[2]==="-")
    draw("第 "+(rounds+1)+" 题",m[1]+" "+m[2]+" "+m[3]+" = ?")
  }else if(op==="score"||op==="number")draw(title||"得分",String(v),true)
  else if(op==="progress"&&v>=0&&v<=100)draw(title,v+"%",true,v)
  else if(["card","quiz","choices"].includes(op))draw(title.slice(0,16),text.slice(0,32))
  else throw Error()
  expiry=until(expected!==undefined||secret!==undefined)
  return {ok:true}
}
