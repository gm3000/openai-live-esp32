// One opt-in microphone session per round, independent of Live and its credentials.
class AnswerMic {
  constructor(button,onDigit){
    this.button=button
    this.onDigit=onDigit
    this.turn=0
    this.current=null
    this.available=location.protocol==='https:'||location.hostname==='localhost'
    button.hidden=!this.available
    button.onclick=()=>{
      if(this.current)this.stop()
      else if(this.canAnswer())this.start()
    }
    document.addEventListener('visibilitychange',()=>{if(document.hidden)this.stop()})
    window.addEventListener('pagehide',()=>this.stop())
  }
  show(text,style=''){
    this.button.className=style
    this.button.querySelector('span').textContent=text
    this.button.setAttribute('aria-pressed',String(!!this.current))
    this.button.setAttribute('aria-label',text+(this.current?'，点按关麦':'，点按开麦'))
  }
  async post(pcm,signal){
    const response=await fetch('/math/voice',{method:'POST',headers:{'Content-Type':'application/octet-stream'},
      body:pcm,signal,credentials:'same-origin',redirect:'error'})
    if(!response.ok)throw Error(response.status===401?'pair':'offline')
    return response.json()
  }
  async start(){
    if(this.current||!this.available||document.hidden)return
    if(!navigator.mediaDevices?.getUserMedia||!window.AudioWorkletNode){
      this.show('请点数字作答','retry')
      return
    }
    const s=this.current={boot:new AbortController(),timeouts:0}
    this.onWait?.()
    this.show('正在准备')
    s.limit=setTimeout(()=>this.stop('点一下，重新开麦'),5*60*1000)
    s.loading=setTimeout(()=>{if(this.current===s)this.stop('可点数字，或重试开麦')},15000)
    try{
      const ctx=s.ctx=new AudioContext()
      // Start both user-gesture-dependent operations before the first await.
      const resumed=ctx.resume()
      const mic=navigator.mediaDevices.getUserMedia({audio:{
        channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:true
      },video:false}).then(stream=>{
        if(this.current!==s){stream.getTracks().forEach(t=>t.stop());return}
        s.stream=stream
        stream.getTracks().forEach(track=>{
          track.onended=track.onmute=()=>{if(this.current===s)this.stop('麦克风暂停，点按重开')}
        })
      })
      const [, , ,info]=await Promise.all([resumed,mic,ctx.audioWorklet.addModule('capture.js',{credentials:'same-origin'}),
        this.post(new Uint8Array(),s.boot.signal)])
      if(this.current!==s)return
      if(!info.ready||ctx.sampleRate<16000||!s.stream.active)throw Error('offline')
      const node=s.node=new AudioWorkletNode(ctx,'answer-capture',{outputChannelCount:[1]})
      node.onprocessorerror=()=>{if(this.current===s)this.stop('可点数字，或重试开麦')}
      node.port.onmessage=e=>this.event(s,e.data)
      s.source=ctx.createMediaStreamSource(s.stream)
      s.source.connect(node).connect(ctx.destination)
      clearTimeout(s.loading)
      if(this.canAnswer())this.onReady?.()
      this.arm()
    }catch(err){
      if(this.current===s)this.stop(err.name==='NotAllowedError'?'未开麦，可点数字':
        err.message==='pair'?'请回首页配对':'可点数字，或重试开麦')
    }
  }
  cancel(){
    this.turn++
    const s=this.current
    if(!s)return
    s.request?.abort()
    clearTimeout(s.timer)
    s.node?.port.postMessage(0)
  }
  arm(message='说答案',style=''){
    const s=this.current
    if(!s?.node)return
    this.cancel()
    if(!this.canAnswer())return
    s.spokeAt=null
    if(style==='retry')this.onWait?.()
    this.show(message,style)
    s.node.port.postMessage({turn:this.turn,wide:this.wide?.()===true})
    s.timer=setTimeout(()=>this.stop('点一下，重新开麦'),60000)
  }
  async event(s,data){
    const valid=()=>s===this.current&&data.turn===this.turn&&!document.hidden&&this.canAnswer()
    if(!valid())return
    if(data.speaking){
      // Timestamp the beginning of the answer, before endpointing and HTTP.
      s.spokeAt=performance.now()
      this.onSpeaking?.(s.spokeAt)
      if(!valid())return
      this.show('我在听','hearing')
      return
    }
    if(data.long){this.arm('直接说答案吧','retry');return}
    if(!data.pcm||s.pending===data.turn)return
    s.pending=data.turn
    this.show('听到了')
    const task=s.request=new AbortController()
    const timeout=setTimeout(()=>task.abort(),1800)
    try{
      const {digit}=await this.post(data.pcm,task.signal)
      if(!valid())return
      if(task.signal.aborted)throw Error('timeout')
      s.timeouts=0
      if(!Number.isInteger(digit)||digit<0||digit>200){
        this.arm('请再说一次','retry')
        return
      }
      this.show('听到 '+digit)
      this.onDigit(String(digit),s.spokeAt)
    }catch(err){
      if(!valid())return
      this.onWait?.()
      // Discard the old answer. Only a fresh utterance can be submitted.
      if(task.signal.aborted&&++s.timeouts===1)this.arm('网络慢，再说一次','retry')
      else this.stop(err.message==='pair'?'请回首页配对':'可点数字，或重试开麦')
    }finally{clearTimeout(timeout)}
  }
  stop(message='开麦答题'){
    const s=this.current
    if(s){
      this.cancel()
      this.current=null
      clearTimeout(s.limit)
      clearTimeout(s.loading)
      s.boot.abort()
      s.stream?.getTracks().forEach(t=>t.stop())
      s.source?.disconnect()
      s.node?.port.close()
      s.node?.disconnect()
      if(s.ctx)s.ctx.close().catch(()=>{})
    }
    this.show(message)
    if(s)this.onStop?.(message)
  }
}
