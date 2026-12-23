import * as core from './interaction.mjs'
const canvas=document.querySelector<HTMLCanvasElement>("#face")!
const pen=canvas.getContext("2d")!
const colors:Record<string,string>={Calm:"#81d4cb",Happy:"#ff982e",Laugh:"#ffbe58",Curious:"#38eabb",Thinking:"#ae88ff",Surprise:"#ffe065",Sad:"#519aff",Shy:"#ff779e",Confused:"#ff794e",Sleepy:"#ad91d9",Sleep:"#6585be"}
let reaction="Calm",motion="",begin=0,until=0,strength=1,story:string[]=[],length=0,elapsed=0,lastSound=0
let nextMood="Calm",fade=0,power=0,motionAt=0,later="",duration=0
let last=0,lips=0,blinkAt=2800
export function resetFace(){
  reaction="Calm";motion="";until=0;story=[];later="";elapsed=0;lastSound=0
}
export function pose(name:string,gesture:string,ms:number,intensity:number,next=name,carry=0){
  if(!Object.hasOwn(colors,name)||!Number.isFinite(ms)||!Number.isFinite(intensity)) throw Error()
  if(!Object.hasOwn(colors,next)||![0,15,30,60].includes(carry))throw Error()
  resetFace();reaction=name;nextMood=next;motion=gesture;begin=motionAt=performance.now()
  duration=Math.min(8000,Math.max(1000,ms));fade=carry*1000;until=begin+duration+fade
  power=Math.round(Math.max(0,Math.min(intensity,1))*100)
}
export function narrate(title:string,seconds:number,gesture:string){
  const beats=title.split(",").map(x=>x.trim())
  if(beats.length<2||beats.length>6||beats.some(x=>!Object.hasOwn(colors,x))||seconds<4||seconds>24)throw Error()
  resetFace();story=beats;length=seconds*1000;begin=performance.now();[motion,later=""]=gesture.split(",").map(x=>x.trim());strength=.85
}
export function interrupt(){if(story.length)resetFace()}
export function animate(time:number,level:number){
  const dt=Math.min(100,time-last);last=time
  lips+=(level-lips)*Math.min(1,dt/75)
  let mood=reaction
  if(story.length){
    const status=core.sc_state(time-begin,length,time-(lastSound||begin),!!lastSound)
    if(status===1||status===2)resetFace()
    else {
      if(status===3){later="";until=0}
      if(level>.03){
        const first=!lastSound
        if(!first)elapsed+=dt
        lastSound=time
        const cue=core.sc_cue(elapsed,true,first,true)
        if(cue===1)motionAt=time
        if(cue===2&&later){motion=later;later="";motionAt=time}
        const index=core.sc_beat(elapsed,length,story.length)
        if(index<0)resetFace()
        else {mood=reaction=story[index];until=time+1800}
      }
    }
  }else if(time<until){
    if(core.sc_second(time-begin,duration))mood=nextMood
    strength=core.sc_strength(time-begin,duration,fade,power)/100
  }
  if(canvas.hidden)return
  const p=pen,active=time<until,m=active?mood:"Calm",warm="#fff8eb"
  p.clearRect(0,0,720,460);p.save()
  const glow=p.createRadialGradient(360,262,22,360,262,355)
  glow.addColorStop(0,colors[m]+(active?"20":"06"));glow.addColorStop(1,colors[m]+"00")
  p.fillStyle=glow;p.fillRect(0,0,720,460)
  const beat=active?Math.sin(Math.min(1,(time-motionAt)/1450)*2*Math.PI):0
  const tilt=["shake","sway","hello","celebrate"].includes(motion)?beat*.13:motion==="none"?0:beat*.04
  p.translate(360+9*Math.sin(time/3600),215+6*Math.sin(time/1100)+(["nod","bow","celebrate"].includes(motion)?Math.abs(beat)*30:0));p.rotate(tilt)
  function line(x:number,y:number,w:number,h:number,bend:number,c=warm){
    p.beginPath();p.moveTo(x-w,y);p.quadraticCurveTo(x,y+bend,x+w,y)
    p.strokeStyle=c;p.lineWidth=h;p.lineCap="round";p.stroke()
  }
  if(time-blinkAt>155)blinkAt=time+2300+Math.random()*3800
  const closed=time>=blinkAt || m==="Sleep"||m==="Sleepy"
  for(const side of [-1,1]){
    const x=side*141+(m==="Thinking"?20:0)
    const y=-24+(m==="Thinking"?-32:0)+(m==="Confused"?side*14:0)
    line(side*188,75,27,m==="Shy"?31:20,0,m==="Sad"?"#84baff":"#ff7194")
    if(closed)line(x,y,37,14,4)
    else if(m==="Happy"||m==="Laugh"||m==="Shy")line(x,y+18,36+strength*8,14+8*strength,-60-29*strength)
    else if(m==="Sad")line(x,y,34,18,44)
    else{
      const h=(m==="Surprise"?132:(m==="Curious"||m==="Confused")?90-side*24:106)
      p.fillStyle=warm;p.beginPath();p.roundRect(x-33,y-h/2,66,h,33);p.fill()
    }
  }
  if(m==="Curious"||m==="Confused"){
    p.font="bold 68px system-ui";p.fillStyle=colors[m];p.fillText("?",202,-83)
  }
  if(lips>.06||m==="Surprise"||m==="Laugh"){
    p.fillStyle=warm;p.beginPath();p.ellipse(0,74,31,13+Math.max(lips,m==="Surprise"?.7:.05)*38,0,0,Math.PI*2);p.fill()
  }else line(0,60,42,16,m==="Sad"?-36:m==="Thinking"?6:50)
  p.restore()
}
export function sample(analyser?:AnalyserNode){
  if(!analyser)return 0
  analyser.getByteTimeDomainData(wave)
  let energy=0
  for(const n of wave)energy+=(n-128)**2
  return Math.min(1,Math.sqrt(energy/wave.length)/17)
}
const wave=new Uint8Array(512)
