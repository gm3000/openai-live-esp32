// Verify delivery and reload in an isolated browser with local assets only.
import {createRequire} from 'node:module'
import assert from 'node:assert/strict'
import {fileURLToPath} from 'node:url'
const browserType=process.argv[2]||'chromium'
const pw=createRequire(import.meta.url)(process.env.PLAYWRIGHT||'playwright')
const browser=await pw[browserType].launch(browserType==='chromium'?{executablePath:process.env.CHROME}:{})
try{
  const page=await browser.newPage({viewport:{width:390,height:844},reducedMotion:'no-preference'})
  page.setDefaultTimeout(9000)
  await page.route('**/*',route=>{
    const url=new URL(route.request().url())
    if(url.origin!=='http://localhost'||!/^\/(math|fonts)\/[a-z]+\.(js|css|html|ttf|png)$/.test(url.pathname))return route.abort()
    return route.fulfill({path:fileURLToPath(new URL('./dist'+url.pathname,import.meta.url))})
  })
  await page.goto('http://localhost/math/index.html')
  assert.equal(await page.evaluate(()=>progressKey),'stackchan.math.test.v1')
  const red=page.locator('.buddy').nth(2)
  const verify=async(n,items)=>{
    assert.equal(await red.locator('span').textContent(),String(n))
    assert.equal(await red.locator('.loot').isVisible(),items>0)
    assert.equal(await red.locator('.loot b').textContent(),String(items))
  }
  // Exercise the same saved state as a child who already earned fourteen partners.
  await page.evaluate(()=>{
    let s={...Trainer.fresh(),length:5}
    for(let i=0;i<5;i++){
      s=transition(s,'pick2')
      if(!i)s=transition(s,'hint')
      while(s.tab==='play')s=transition(s,String(question(s).answer),1400)
      s=transition(s,'back')
    }
    localStorage.setItem(progressKey,Trainer.encode(s))
  })
  await page.reload()
  await verify(14,0)
  const complete=()=>page.evaluate(()=>{
    act('pick2')
    for(let i=0;i<4;i++)state=transition(state,String(question(state).answer),1200)
    draw()
    void answer(String(question(state).answer))
  })
  await complete()
  await page.waitForFunction(()=>!locked)
  await verify(17,0)
  await page.reload()
  await verify(17,0)
  await page.click('#exchange')
  await page.locator('#partners button').first().click()
  assert.ok(await page.isDisabled('#redeem'))
  await page.locator('#partners button').nth(2).click()
  assert.ok(await page.isDisabled('#more'))
  assert.match(await page.textContent('#remainder'),/还剩 2 只/)
  if(process.env.SHOTS)await page.screenshot({path:process.env.SHOTS+'/shop.png'})
  await page.click('#cancelTrade')
  await verify(17,0)
  await page.click('#exchange')
  await page.click('#redeem')
  await page.waitForSelector('.delivery')
  assert.equal(await page.locator('.delivery .porter').count(),2)
  await page.waitForTimeout(1000)
  await verify(17,0)
  if(process.env.SHOTS)await page.screenshot({path:process.env.SHOTS+'/carry.png'})
  await page.waitForFunction(()=>!locked)
  await verify(2,1)
  if(process.env.SHOTS)await page.screenshot({path:process.env.SHOTS+'/loot.png'})
  await page.reload()
  await verify(2,1)
  await page.emulateMedia({reducedMotion:'reduce'})
  await complete()
  await page.waitForFunction(()=>!locked)
  await verify(5,1)
  await page.emulateMedia({reducedMotion:'no-preference'})
  await page.evaluate(()=>{
    for(let i=0;i<3;i++){
      let s=transition(state,'pick2')
      while(s.tab==='play')s=transition(s,String(question(s).answer),1200)
      state=transition(s,'back')
    }
    saveProgress(state)
    updateCount(2,state.groups[2].count)
  })
  await verify(14,1)
  await complete()
  await page.waitForFunction(()=>!locked)
  await verify(17,1)
  await page.click('#exchange')
  await page.click('#redeem')
  await page.waitForSelector('.delivery')
  await page.reload()
  await verify(2,2)
  const saved=()=>page.evaluate(()=>JSON.parse(localStorage.getItem(progressKey)))
  const before=await saved()
  await page.goto('http://localhost/math/index.html?rewards=reset')
  await page.click('#cancelReset')
  assert.deepEqual(await saved(),before)
  await verify(2,2)
  await page.click('#history')
  await page.click('#resetRewards')
  await page.click('#confirmReset')
  await verify(0,0)
  await page.reload()
  await verify(0,0)
  for(const g of before.groups){g.rewardBase=g.count;g.redeemed=0}
  assert.deepEqual(await saved(),before)
  await page.emulateMedia({reducedMotion:'reduce'})
  await page.evaluate(()=>{
    for(let i=0;i<11;i++){
      let s=transition(state,'pick2')
      while(s.tab==='play')s=transition(s,String(question(s).answer),1200)
      state=transition(s,'back')
    }
    saveProgress(state)
  })
  await page.reload()
  await verify(33,0)
  await page.click('#exchange')
  await page.click('#more')
  await page.click('#fewer')
  await page.click('#more')
  assert.match(await page.textContent('#remainder'),/还剩 3 只/)
  await page.click('#redeem')
  await page.reload()
  await verify(3,2)
  await page.evaluate(()=>badges.forEach((_,i)=>{
    state.groups[i].redeemed=11
    updateCount(i,state.groups[i].count+11*Trainer.treasures[i].cost+103)
  }))
  for(const [width,height] of [[320,240],[390,844],[768,1024],[844,390]]){
    await page.setViewportSize({width,height})
    if(process.env.SHOTS)await page.screenshot({path:process.env.SHOTS+'/home'+width+'.png'})
    assert.ok(await page.evaluate(()=>document.body.scrollWidth<=innerWidth&&[...document.querySelectorAll('.foot button,.foot a')].every(el=>el.getBoundingClientRect().height<=45)), 'actions at '+width+'x'+height)
    await page.click('#exchange')
    assert.ok(await page.evaluate(()=>shop.scrollWidth<=shop.clientWidth+1),'shop at '+width+'x'+height)
    await page.click('#cancelTrade')
    assert.ok(await page.evaluate(()=>badges.every(el=>{
      const rect=el.getBoundingClientRect()
      const box=el.querySelector('.loot').getBoundingClientRect()
      return box.bottom<=rect.bottom+1&&box.left>=rect.left&&box.right<=rect.right
    })), 'treasure layout at '+width+'x'+height)
  }
  console.log(browserType+': delivery, reload, carry-over, repeated exchange and header passed')
}finally{await browser.close()}
