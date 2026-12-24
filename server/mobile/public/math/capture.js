// Downmix the mic to 16 kHz mono and emit at most one utterance per arm.
// No audio goes to the output. The node stays connected to keep Safari processing.
class AnswerCapture extends AudioWorkletProcessor {
  constructor(){
    super()
    this.block=new Int16Array(160)
    this.audio=new Int16Array(38400)
    this.floor=.002
    this.reset(0)
    this.port.onmessage=e=>{
      const config=e.data
      this.endFrames=config?.wide?29:16
      this.reset(config?.turn??config)
    }
  }
  reset(turn){
    this.turn=turn
    this.tick=this.acc=this.used=this.pos=this.sum=0
    this.length=this.hot=this.quiet=0
    this.started=false
    this.audio.fill(0)
  }
  frame(){
    const rms=Math.sqrt(this.sum/160)
    this.sum=this.pos=0
    const strong=rms>Math.max(.007,this.floor*3.5)
    if(!this.started){
      if(!strong)this.floor=Math.min(.015,this.floor*.96+rms*.04)
      this.hot=strong?this.hot+1:Math.max(0,this.hot-1)
      if(this.length>=3200){
        this.audio.copyWithin(0,160,3200)
        this.length-=160
      }
      if(this.hot>=4){
        this.started=true
        this.port.postMessage({turn:this.turn,speaking:true})
      }
    }
    this.audio.set(this.block,this.length)
    this.length+=160
    if(!this.started)return
    this.quiet=rms>Math.max(.004,this.floor*2.15)?0:this.quiet+1
    if(this.quiet>=this.endFrames){
      const pcm=this.audio.slice(0,this.length)
      this.port.postMessage({turn:this.turn,pcm,end:currentTime-this.endFrames*.01},[pcm.buffer])
      this.reset(0)
    }else if(this.length>=this.audio.length){
      // Never submit a truncated chunk of a sentence.
      this.port.postMessage({turn:this.turn,long:true})
      this.reset(0)
    }
  }
  process(inputs){
    const input=inputs[0]?.[0]
    if(input&&this.turn){
      for(let i=0;i<input.length&&this.turn;i++){
        this.acc+=input[i]
        this.used++
        this.tick+=16000
        if(this.tick>=sampleRate){
          this.tick-=sampleRate
          const v=Math.min(1,Math.max(-1,this.acc/this.used))
          this.acc=this.used=0
          this.block[this.pos++]=Math.round(v*32767)
          this.sum+=v*v
          if(this.pos===160)this.frame()
        }
      }
    }
    return true
  }
}
registerProcessor('answer-capture',AnswerCapture)
