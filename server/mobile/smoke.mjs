// Uses an installed Playwright and an isolated browser. No network or physical media.
import {createRequire} from 'node:module'
import {fileURLToPath} from 'node:url'
import assert from 'node:assert/strict'
const {chromium} = createRequire(import.meta.url)(process.env.PLAYWRIGHT || 'playwright')
const browser=await chromium.launch({executablePath:process.env.CHROME})
try {
  const p=await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true})
  const errors=[],offers=[]
  p.on('pageerror',e=>errors.push(e.name))
  await p.route('**/*',route=>{
    const url=new URL(route.request().url())
    assert.equal(url.origin,'http://localhost:47822')
    if(url.pathname==='/status')return route.fulfill({json:{ready:false}})
    if(url.pathname==='/turn')return route.fulfill({json:{username:"grant",credential:"temporary",urls:"turn:192.168.0.120:3478"}})
    if(url.pathname==='/offer'){
      offers.push(route.request().postDataJSON())
      return route.fulfill({json:{session:'test',sdp:'test'}})
    }
    if(route.request().method()==='POST')return route.fulfill({json:{}})
    return route.fulfill({path:fileURLToPath(new URL('./dist'+(url.pathname==='/'?'/index.html':url.pathname),import.meta.url))})
  })
  await p.addInitScript(()=>{
    navigator.mediaDevices.getUserMedia=async()=>({getTracks:()=>[{stop(){window.stopped=true}}],getAudioTracks:()=>[]})
    window.sent=[]
    window.RTCPeerConnection=class extends EventTarget {
      iceGatheringState='complete'
      createDataChannel(){return window.dc={readyState:'open',send:data=>sent.push(JSON.parse(data))}}
      constructor(config){super();window.config=config}
      getConfiguration(){return window.config??{}}
      async getStats(){return new Map([
        ['audio',{type:'inbound-rtp',kind:'audio',packetsReceived:98,packetsLost:2,jitter:.012}],
        ['pair',{type:'candidate-pair',state:'succeeded',nominated:true,localCandidateId:'local'}],
        ['local',{candidateType:'prflx'}]
      ])}
      setConfiguration(config){window.config=config}
      async createOffer(){return {sdp:window.relay?'a=candidate:1 1 udp 1 192.168.0.120 49162 typ relay':'test'}}
      async setLocalDescription(desc){
        if(!window.relay){this.localDescription=desc;return}
        this.iceGatheringState='gathering'
        setTimeout(()=>{this.localDescription=desc;this.dispatchEvent(new Event('icecandidate'))},10)
      }
      async setRemoteDescription(){dc.onmessage({data:JSON.stringify({type:'session.started'})})}
      close(){window.closedPeer=true}
    }
  })
  await p.goto('http://localhost:47822')
  await p.fill('#pin','00000000')
  await p.click('#pair button')
  for(const scene of ['pose','story','card']){
    await p.click('#settings')
    await p.selectOption('#scene',scene)
    await p.click('#play-preview')
    assert.equal(await p.textContent('#state'),'本地预览')
    await p.waitForTimeout(220)
    assert.ok(await p.isVisible(scene==='card'?'#card':'#face'))
    await p.click('#stage')
    assert.ok(await p.isVisible('#face'))
    assert.equal(offers.length,0)
  }
  await p.click('#call')
  await p.waitForSelector('.live')
  assert.match(await p.textContent('#route-detail'),/实际连接 · 浏览器直连/)
  async function stage(call,op,title='',value=0) {
    return p.evaluate(async args=>{
      const item={type:'function_call',call_id:args.call,name:'stage',arguments:JSON.stringify({...args,text:''})}
      for(const type of ['response.output_item.done','response.completed']){
        await dc.onmessage({data:JSON.stringify({type:'response.event',delegation_id:'d1',event:{type,item}})})
      }
      return sent.length
    },{call,op,title,value})
  }
  assert.equal(await stage('1','math','7+8'),2)
  assert.match(await p.innerText('#card'),/7 \+ 8/)
  assert.equal(await stage('2','answer','',15),4)
  assert.match(await p.innerText('#card'),/1\/1/)
  assert.equal(await stage('2','answer','',15),4)
  await p.waitForSelector('#face',{state:'visible',timeout:6200})
  await stage('num','number','结果',15)
  assert.ok(await p.isVisible('#card'))
  await p.waitForSelector('#face',{state:'visible',timeout:6200})
  await p.setViewportSize({width:1024,height:768})
  await stage('3','progress','进度',75)
  assert.equal(await p.locator('progress').evaluate(x=>x.value),75)
  await stage('4','story','Curious,Happy',12)
  assert.ok(await p.isVisible('#face'))
  await p.click('#call')
  assert.ok(await p.evaluate(()=>window.stopped&&window.closedPeer))
  assert.match(await p.textContent('#quality'),/上次通话 · 直连 · 下行丢包 2.0% · 采样最高抖动 12 ms/)
  assert.equal(offers.length,1)
  assert.equal(offers[0].grant,undefined)
  await p.click('#settings')
  await p.selectOption('#route','relay')
  await p.click('#back')
  await p.click('#call')
  await p.waitForFunction(()=>document.querySelector('#caption').textContent.includes('未获得中继'))
  assert.equal(offers.length,1)
  assert.equal(await p.evaluate(()=>config.iceTransportPolicy),'relay')
  await p.evaluate(()=>window.relay=true)
  await p.click('#call')
  await p.waitForSelector('.live',{timeout:3000})
  assert.match(await p.textContent('#route-detail'),/实际连接 · Mac mini 中继/)
  assert.equal(offers[1].grant,'grant')
  assert.equal(await p.isDisabled('#route'),true)
  await p.click('#call')
  assert.equal(await p.evaluate(()=>localStorage.getItem('mobile-route')),'relay')
  assert.deepEqual(errors,[])
  console.log('Browser simulation passed')
}finally{await browser.close()}
