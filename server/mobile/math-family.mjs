// Local assets and an independent temporary SQLite database, no household credentials.
import {createRequire} from 'node:module'
import assert from 'node:assert/strict'
import {mkdtempSync,readFileSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {spawnSync} from 'node:child_process'
import {runInNewContext} from 'node:vm'
const type=process.argv[2]||'webkit'
const pw=createRequire(import.meta.url)(process.env.PLAYWRIGHT||'playwright')
const browser=await pw[type].launch(type==='chromium'?{executablePath:process.env.CHROME}:{})
const root=mkdtempSync(join(tmpdir(),'family-test-'))
const source=readFileSync('dist/math/trainer.js','utf8')
const T=runInNewContext(source+'\nTrainer')
const url='http://localhost/math/index.html'
const origin=new URL(url).origin
function fixture(ms){
  let s=T.transition(T.fresh(),'focus4')
  while(s.tab==='play')s=T.transition(s,String(T.question(s).answer),ms)
  for(const g of s.groups)delete g.redeemed
  return T.encode(s)
}
const old='stackchan.math.v1',cache='stackchan.math.family.v2'
function exchange(req){
  const python='import sys,json,math_progress,pathlib;print(json.dumps(math_progress.exchange(pathlib.Path(sys.argv[1]),json.load(sys.stdin))))'
  const result=spawnSync('.venv/bin/python',['-c',python,root],{cwd:'..',input:JSON.stringify(req),encoding:'utf8'})
  assert.equal(result.status,0,result.stderr)
  return JSON.parse(result.stdout)
}
let drop=false
async function device(raw){
  const ctx=await browser.newContext({storageState:{cookies:[],origins:[{origin,localStorage:[
    {name:'stackchan.math.test.v1',value:'never-import'},...(raw?[{name:old,value:raw}]:[])
  ]}]}})
  const page=await ctx.newPage()
  page.setDefaultTimeout(6500)
  page.on('pageerror',err=>console.error(err.message))
  await page.route('**/*',async route=>{
    const req=route.request(),u=new URL(req.url())
    if(u.origin!==origin)return route.abort()
    if(u.pathname==='/math/progress'){
      const data=req.postDataJSON(),[status,body]=exchange(data)
      if(drop&&data.raw){drop=false;return route.abort()}
      return route.fulfill({status,json:body})
    }
    if(!/^\/(math|fonts)\/[a-z]+\.(js|css|html|ttf|png)$/.test(u.pathname))return route.abort()
    const path='dist'+u.pathname
    if(['/math/practice.js','/math/battle.js'].includes(u.pathname)){
      const body=readFileSync(path,'utf8').replace(/^const sharedHome=.*$/m,"const sharedHome=location.origin==='http://localhost'")
      return route.fulfill({body,contentType:'text/javascript'})
    }
    return route.fulfill({path})
  })
  await page.goto(url)
  await ready(page)
  return page
}
const ready=p=>p.waitForFunction(()=>!document.querySelector('#loading').open&&document.querySelector('#location').textContent==='已同步到 Mac mini')
const count=p=>p.evaluate(()=>Object.values(state.days).reduce((n,d)=>n+d.n,0))
try{
  const first=fixture(1250)
  const a=await device(first)
  assert.equal(await count(a),10)
  assert.equal(await a.evaluate(k=>localStorage.getItem(k),old),first)
  const b=await device(fixture(800))
  assert.equal(await count(b),20)
  await a.evaluate(()=>family.sync())
  assert.equal(await count(a),20)
  await a.click('#history')
  assert.match(await a.locator('#speed-report').textContent(),/0.80/)
  await a.click('#dismiss')
  await a.evaluate(k=>localStorage.removeItem(k),cache)
  await a.reload()
  await ready(a)
  assert.equal(await count(a),20)
  drop=true
  await a.evaluate(()=>act('pick2'))
  await a.waitForFunction(()=>!document.querySelector('#syncWarning').hidden)
  await a.reload()
  await ready(a)
  await a.evaluate(()=>act('pick2'))
  await a.evaluate(()=>answer(String(question(state).answer),false,performance.now()))
  await ready(a)
  await b.evaluate(()=>family.sync())
  assert.equal(await count(b),21)
  await b.click('#history')
  await b.click('#resetRewards')
  await b.click('#confirmReset')
  await ready(b)
  const c=await device()
  assert.equal(await count(c),21)
  assert.equal(await c.evaluate(()=>state.drills['4@10'].best),800)
  assert.ok(await c.evaluate(()=>state.groups.every((g,t)=>Object.values(Trainer.stock(t,g)).every(n=>!n))))
  assert.equal(await c.evaluate(()=>localStorage.getItem('stackchan.math.test.v1')),'never-import')
  await c.locator('.buddy').nth(4).click()
  await c.click('#length')
  await c.selectOption('#size','15')
  await c.fill('#seconds','1')
  await c.click('#applyGoal')
  await ready(c)
  await c.click('#manual')
  await c.waitForSelector('#clock.over')
  assert.equal(await c.textContent('#step'),'1 / 15')
  await c.click('#back')
  await ready(c)
  await b.reload()
  await ready(b)
  assert.equal(await b.textContent('#length'),'15 题 · 00:01')
  await b.click('#manual')
  await b.waitForSelector('#clock.over')
  await b.evaluate(async()=>{
    for(let i=0;i<15;i++)await answer(String(question(state).answer))
  })
  await ready(b)
  assert.match(await b.textContent('#score'),/15 题.*完成啦/)
  await c.reload()
  await ready(c)
  assert.equal(await count(c),36)
  await c.locator('.buddy').nth(2).click()
  assert.match(await c.textContent('#length'),/10 题 · 不限时/)
  await ready(c)
  await c.click('#battleLink')
  await c.waitForFunction(()=>typeof mode!=='undefined'&&mode==='ready')
  const skipped=[]
  c.on('console',msg=>{if(msg.text().includes('奖励动画已跳过'))skipped.push(msg.text())})
  await c.evaluate(()=>{which=8;skill=2;prepare()})
  await c.click('#manual')
  drop=true
  await c.evaluate(async()=>{
    if(location.origin!=='http://localhost')throw Error()
    const delay=window.setTimeout
    window.setTimeout=(fn,t,...args)=>delay(fn,t===240?0:t,...args)
    for(let i=0;i<200;i++)await respond(String(qs[i].answer))
    window.setTimeout=delay
  })
  await c.waitForSelector('.loaded .cargo')
  assert.equal(await c.locator('.runner').count(),2)
  assert.match(await c.textContent('#total'),/金苹果 × 0/)
  await c.waitForFunction(()=>!committing)
  assert.equal(await c.locator('.delivery').count(),0)
  assert.match(await c.textContent('#total'),/金苹果 × 1/)
  assert.match(await c.textContent('#prize'),/金苹果/)
  await c.evaluate(()=>family.sync())
  await c.waitForFunction(()=>!family.pending())
  await b.reload()
  await ready(b)
  assert.equal(await count(b),236)
  assert.equal(await b.evaluate(()=>state.battles.length),1)
  assert.equal(await b.evaluate(()=>Trainer.stock(2,state.groups[2]).items),1)
  await b.click('#history')
  assert.match(await b.textContent('#battle-report'),/200\/200/)
  const db=spawnSync('.venv/bin/python',['-c',"import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute('select count(*),max(correct) from battles').fetchone())",join(root,'math-family.sqlite3')],{cwd:'..',encoding:'utf8'})
  assert.equal(db.stdout.trim(),'(1, 200)')
  await c.evaluate(()=>{
    which=0;prepare();begin(false)
    answers=qs.slice(0,-1).map(q=>({q,ok:true,ms:500}))
    num=correct=answers.length
    showQuestion()
    void respond(qs[num].answer)
  })
  await c.waitForFunction(()=>document.querySelectorAll('.runner').length===3)
  assert.equal(await c.locator('.cargo').count(),0)
  assert.equal(await c.isDisabled('#next'),true)
  await c.waitForFunction(()=>!committing)
  assert.equal(await c.locator('.delivery').count(),0)
  assert.match(await c.textContent('#prize'),/\+3/)
  assert.deepEqual(skipped,[])
  await c.waitForFunction(()=>!family.pending())
  await b.reload()
  await ready(b)
  await b.evaluate(()=>{
    let s=state
    for(let i=0;i<4;i++){
      s=transition(s,'pick2')
      while(s.tab==='play')s=transition(s,String(question(s).answer),900)
      s=transition(s,'back')
    }
    setMode(s)
  })
  await ready(b)
  await b.reload()
  await ready(b)
  const stock=p=>p.evaluate(()=>Trainer.stock(2,state.groups[2]))
  assert.deepEqual(await stock(b),{buddies:15,items:1})
  await b.click('#exchange')
  await b.click('#redeem')
  await b.waitForFunction(()=>!locked&&!family.pending())
  await a.reload()
  await ready(a)
  assert.deepEqual(await stock(a),{buddies:0,items:2})
  console.log(type+': paired simulation, two legacy imports, retry after lost response, third device, score, reset, 200 problems and unique battle reward passed')
} finally {
  await browser.close()
  rmSync(root,{recursive:true,force:true})
}
