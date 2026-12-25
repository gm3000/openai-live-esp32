// Compare real pointer hit tests and rendered frames, without a server or microphone.
import {createRequire} from 'node:module'
import assert from 'node:assert/strict'
import {fileURLToPath} from 'node:url'
const browserType=process.argv[2]||'chromium'
const pw=createRequire(import.meta.url)(process.env.PLAYWRIGHT||'playwright')
const browser=await pw[browserType].launch(browserType==='chromium'?{executablePath:process.env.CHROME}:{})
try{
  const page=await browser.newPage({viewport:{width:1280,height:800},reducedMotion:'reduce'})
  page.setDefaultTimeout(5000)
  await page.route('**/*',route=>{
    const url=new URL(route.request().url())
    if(url.origin!=='http://localhost'||!/^\/(math|fonts)\/[a-z]+\.(js|css|html|ttf|png)$/.test(url.pathname))return route.abort()
    return route.fulfill({path:fileURLToPath(new URL('./dist'+url.pathname,import.meta.url))})
  })
  await page.goto('http://localhost/math/index.html')
  assert.equal(await page.evaluate(()=>progressKey),'stackchan.math.test.v1')
  await page.click('#mixed')
  await page.selectOption('#focus','3')
  await page.selectOption('#range','100')
  await page.evaluate(()=>document.fonts.ready)
  for(const [width,height] of [[320,240],[320,568],[356,700],[390,844],[426,780],[551,780],[768,1024]]){
    await page.setViewportSize({width,height})
    assert.ok(await page.evaluate(()=>{
      const buttons=[...document.querySelectorAll('#daily,#mixed,#focus,#range,#manual,#home,#start')]
      return buttons.every(el=>{
        const r=el.getBoundingClientRect()
        return r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight&&el.scrollWidth<=el.clientWidth+1
      })
    }), 'mixed controls at '+width+'x'+height)
  }
  await page.setViewportSize({width:1280,height:800})
  await page.selectOption('#focus','0')
  await page.selectOption('#range','10')
  await page.click('#manual')
  await page.mouse.move(5,5)
  await page.evaluate(()=>document.fonts.ready)
  const baseline=await page.screenshot({mask:[page.locator('#clock')]})
  for(const sel of ['.buddy','#n1','#hint','#mic','#back','#problem']){
    const button=page.locator(sel).first()
    const rect=await button.boundingBox()
    await button.evaluate(el=>{
      window.crossings=[]
      for(const event of ['pointerenter','pointerleave'])
        el.addEventListener(event,()=>crossings.push(event))
    })
    await button.hover()
    await page.waitForTimeout(160)
    assert.ok(await button.evaluate(el=>el.matches(':hover')),sel+' missed')
    assert.ok(baseline.equals(await page.screenshot({mask:[page.locator('#clock')]})),sel+' changed on hover')
    if(sel==='.buddy'){
      await page.mouse.move(rect.x+rect.width/2,rect.y+rect.height-1.25)
      await page.waitForTimeout(500)
      assert.deepEqual(await page.evaluate(()=>crossings),['pointerenter'])
      assert.ok(baseline.equals(await page.screenshot({mask:[page.locator('#clock')]})),'unstable partner edge')
    }
    await page.mouse.move(5,5)
  }
  await page.click('#back')
  await page.selectOption('#range','100')
  await page.click('#manual')
  await page.evaluate(()=>{
    Trainer.current(state).plan[0]='100.100'
    draw()
  })
  for(const [width,height] of [[1280,800],[1180,480],[844,390],[667,375],[568,320],[390,844],[320,568],[320,240],[768,1024]]){
    await page.setViewportSize({width,height})
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))))
    const measure=()=>page.evaluate(()=>{
      const rect=selector=>document.querySelector(selector).getBoundingClientRect()
      const offsets=['#face','#eyes','#problem','#keys'].map(selector=>{
        const box=rect(selector)
        return Math.abs((box.left+box.right-innerWidth)/2)
      })
      const face=rect('#face')
      return {offset:Math.max(...offsets),y:(face.top+face.bottom)/2,
        fits:face.height>0&&face.top>=rect('#roster').bottom-1&&face.bottom<=rect('#mic').top+1&&
          rect('#keys').bottom<=innerHeight+1&&document.documentElement.scrollWidth<=innerWidth}
    })
    await page.keyboard.type('200')
    assert.equal(await page.textContent('#problem .blank'),'200')
    const wide=await measure()
    const fits=await page.evaluate(()=>{
      const box=document.querySelector('#problem').getBoundingClientRect()
      return [...document.querySelector('#problem').children].every(el=>{
        const part=el.getBoundingClientRect()
        return part.left>=box.left-1&&part.right<=box.right+1&&part.width>10
      })
    })
    assert.ok(fits,'100 + 100 = 200 at '+width+'x'+height)
    await page.locator('.buddy').first().click()
    const single=await measure()
    for(const item of [single,wide]){
      assert.ok(item.fits&&item.offset<1,width+'x'+height+' '+JSON.stringify(item))
    }
    assert.ok(Math.abs(wide.y-single.y)<1,'different face height for single and multi-digit questions')
    await page.locator('.buddy').nth(2).click()
  }
  await page.click('#back')
  await page.selectOption('#range','20')
  for(const [t,id,expected] of [[2,'8.5','8 ＋ 2 ＋ 3'],[3,'13.8','13 − 3 − 5']]){
    await page.selectOption('#focus',String(t))
    await page.click('#manual')
    await page.evaluate(([t,id])=>{
      const r=Trainer.current(state),key=t+'|'+id
      r.plan=[key,...r.plan.filter(value=>value!==key).slice(0,4)]
      draw()
    },[t,id])
    await page.keyboard.type(t===2?'3':'4')
    await page.keyboard.press('Enter')
    await page.waitForSelector('.bridge')
    assert.ok((await page.textContent('.bridge')).includes(expected))
    for(const [width,height] of [[320,240],[320,568],[390,844],[768,1024],[844,390]]){
      await page.setViewportSize({width,height})
      assert.ok(await page.evaluate(()=>{
        const box=s=>document.querySelector(s).getBoundingClientRect()
        const hint=box('.bridge')
        return hint.left>=box('#back').right-1&&hint.right<=box('#hint').left+1&&
          hint.top>=box('#problem').bottom-1&&hint.bottom<=box('#keys').top+1
      }), 'bridge at '+width+'x'+height)
    }
    await page.keyboard.type(t===2?'13':'5')
    await page.keyboard.press('Enter')
    await page.waitForFunction(()=>!locked&&Trainer.current(state).slot===1)
    await page.click('#back')
    await page.reload()
    assert.equal(await page.inputValue('#focus'),String(t))
    assert.equal(await page.textContent('#start span'),t===2?'继续进位加':'继续退位减')
  }
  await page.click('#history')
  assert.match(await page.textContent('#report'),/掌握率/)
  assert.match(await page.textContent('#report .weak'),/退位减/)
  await page.click('#dismiss')
  await page.selectOption('#range','10')
  await page.selectOption('#focus','4')
  await page.click('#manual')
  const signs=[]
  for(let i=0;i<10;i++){
    const q=await page.evaluate(()=>question(state))
    signs.push(q.t)
    assert.ok(await page.isVisible('#send'))
    assert.equal(await page.locator('#middle>i').count(),10)
    await page.keyboard.type(String(q.answer))
    await page.keyboard.press('Enter')
    await page.waitForFunction(()=>!locked)
  }
  assert.equal(signs.filter(t=>t===2).length,5)
  await page.reload()
  assert.match(await page.textContent('#score'),/10\/10.*平均.*最佳/)
  await page.click('#history')
  assert.match(await page.textContent('#speed-report'),/10 以内/)
  console.log(browserType+': centered in 9 viewports, stable hover, carry and borrow hints, resume and report passed')
}finally{
  await browser.close()
}
