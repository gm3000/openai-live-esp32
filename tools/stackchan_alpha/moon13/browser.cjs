const fs = require('node:fs')
const {chromium} = require(process.env.PLAYWRIGHT || 'playwright')
const dir = process.argv[2]
const vectors = fs.readFileSync(dir+'/vectors','utf8').trim().split('\n').map(line=>line.split(' ').map(Number))
async function run() {
  const browser = await chromium.launch({executablePath:process.env.CHROME})
  try {
    const page = await browser.newPage()
    await page.route('https://moon.invalid/**', route => route.request().url().endsWith('.mjs')
      ? route.fulfill({path:dir+'/panel.mjs',contentType:'text/javascript'})
      : route.fulfill({body:'<!doctype html>',contentType:'text/html'}))
    await page.goto('https://moon.invalid/')
    await page.evaluate(async cases => {
      const core = await import('/panel.mjs')
      const {sc_panel_ms} = core
      const tests=[
        ['seconds',[-5000],-1],['seconds',[1001],2],['math',[4,9,true],-5],
        ['points',[2,15,15],3],['compare',[4,5],-1],['second',[2000,4000],true],
        ['strength',[11500,4000,15000,90],15],['state',[2000,16000,1900,true],3],
        ['beat',[3500,16000,4],1],['cue',[12000,true,false,true],2],
        ['cue',[12000,true,false,false],0]
      ]
      for (const [name,args,expected] of tests)
        if(core['sc_'+name](...args)!==expected) throw Error('Mismatch '+name)
      for (const [kind,value,waiting,ms] of cases)
        if (sc_panel_ms(kind,value,!!waiting)!==ms) throw Error('Mismatch '+[kind,value,waiting,ms])
    }, vectors)
    console.log('C++ / MoonBit C / Chromium JS match:',vectors.length)
  } finally { await browser.close() }
}
run().catch(e=>{console.error(e);process.exitCode=1})
