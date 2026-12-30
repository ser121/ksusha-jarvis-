import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
import assert from 'node:assert/strict';
const url=f=>pathToFileURL(resolve(f)).href;
await fs.mkdir('promo',{recursive:true});
const browser=await chromium.launch({channel:'chrome',headless:true});
try {
const p=await browser.newPage();await p.goto(url('assets.html'));
for(const id of ['icon','cover']){
 await p.waitForFunction(id=>document.getElementById(id).href.startsWith('data:image/png'),id);
 const data=await p.locator('#'+id).getAttribute('href');
 await fs.writeFile('promo/'+id+'.png',Buffer.from(data.split(',')[1],'base64'));
}
await p.close();
for(const mobile of [true,false]){
 const width=mobile?360:1280,height=mobile?640:720;
 const ctx=await browser.newContext({viewport:{width,height},deviceScaleFactor:mobile?2:1,isMobile:mobile,hasTouch:mobile,recordVideo:mobile?undefined:{dir:'clips',size:{width,height}}});
 const page=await ctx.newPage(),errors=[];
 page.on('pageerror',e=>errors.push(String(e)));
 await page.goto(url('play.html'));
 await page.waitForFunction(()=>typeof state==='string'&&state==='idle');
 await page.locator('[data-quick="0"]').click();
 await page.locator('#go').click();
 await page.waitForFunction(()=>state==='play');
 const bounds=await page.evaluate(()=>[X-180*S,Y-180*S,innerWidth-X-180*S,innerHeight-Y-180*S]);
 assert(Math.min(...bounds)>-1,'Orbit clipped');
 const hit=async gold=>{
   await page.waitForFunction(gold=>{
     const progress=gold?mod(angle-b-shift)/yellow:mod(angle-a-shift)/green;
     return progress>.30&&progress<.67;
   },gold,{timeout:5000});
   await page.mouse.click(width/2,height/2)
 };
 for(let i=0;i<12;i++){
  if(i===1||i===6)await hit(true);
  await hit(false);
  if(i===3||i===11){
    await page.waitForTimeout(300);
    await page.screenshot({path:'promo/'+(mobile?'mobile':'desktop')+'-'+i+'.png'})
  }
 }
 assert(await page.evaluate(()=>score>0&&state==='play'));
 const best=await page.evaluate(()=>s.best);
 await page.locator('#pause').click();await page.waitForSelector('#back');
 await page.locator('#back').click();
 await page.reload();assert.equal(await page.evaluate(()=>s.best),best);
 assert.deepEqual(errors,[]);
 console.log({mobile,best,bounds});
 const recording=page.video();await ctx.close();
 if(recording)await recording.saveAs('flight.webm')
}
} finally {await browser.close()}
