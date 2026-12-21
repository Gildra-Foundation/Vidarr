const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
(async()=>{const browser=await chromium.launch();try {
for(const [lang,width] of [['ru',1440],['ru',390],['en',1280],['en',320]]){
 const p=await browser.newPage({viewport:{width,height:900},reducedMotion:'reduce',hasTouch:width<500});
 await p.addInitScript(()=>localStorage.setItem("gildra-consent","declined"));
 let posts=0,errs=[];p.on('pageerror',e=>errs.push(e.message.slice(0,110)));
 await p.route('**/api/wow/*-plans**',r=>{if(r.request().method()==='POST')posts++;return r.fulfill({json:{job:null,activeJob:null,formIntent:null}})});
 await p.goto((process.env.PREVIEW_ORIGIN ?? 'http://127.0.0.1:3297')+'/'+(lang==='ru'?'ru/':'')+'dev/character-preview/zulut',{timeout:90000});await p.evaluate(()=>document.fonts.ready);await p.waitForTimeout(900);
 for (let [index,source] of [[0,'auction'],[1,'loot'],[2,'auction'],[3,'loot']]){
 const row=p.locator('[data-character-equipment] li button[aria-pressed]').nth(index);
 if(width<500)await row.tap();else {await row.focus();await p.keyboard.press('Enter')}
 const menu=p.locator('[data-find-slot]');await menu.waitFor({timeout:8000});const slot=await menu.getAttribute('data-find-slot');
 if(!index){await p.waitForTimeout(350);const box=await menu.boundingBox();assert(box.y>=0&&box.y+box.height<=900);if(process.env.CAPTURE_DIR) await p.screenshot({path:process.env.CAPTURE_DIR+'/gear-menu'+width+'.jpg',quality:88})}
 await menu.locator('[data-find-source='+source+']').click();
 const panel=source==='auction'?'[data-auction-gear]':'[data-gear-farm]';
 await p.locator(panel+' [name=selectedSlots][value='+slot+']:checked').waitFor({timeout:12000});
 assert.equal(await p.locator(panel+' [name=selectedSlots]:checked').count(),1);
 assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
 }
 assert.equal(posts,0);assert.deepEqual(errs,[]);console.log('PASS',lang,width);await p.close()
}
}finally{await browser.close()}})()
