// Exercise the real Next.js form against the dedicated dev site. Save private test results locally.
import assert from "node:assert/strict";
import { mkdir, readdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { chromium } from "playwright";

const directory = path.resolve(process.argv[2] ?? "");
const selected = process.argv.slice(3);
const allFiles = (await readdir(path.join(directory,"profiles"))).filter(p=>p.endsWith(".json")).sort();
const files = allFiles.filter(p=>!selected.length || selected.includes(p.slice(0,-5)));
assert(files.length,"Export the website control characters first");
const host = "https://dev.wowarcana.com";
const endpoint = host+"/api/wow/forever/auction";
const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
await mkdir(path.join(directory,"results"),{recursive:true});
try {
  for (const file of files) {
    const index=allFiles.indexOf(file);
    const name=file.slice(0,-5),ru=index%2===0;
    const context=await browser.newContext({viewport:index%2===0?{width:390,height:844}:{width:1400,height:940},
      reducedMotion:"reduce",locale:ru?"ru-RU":"en-US"});
    try {
      const page=await context.newPage();
      const errors=[];
      page.on("pageerror",error=>errors.push(String(error)));
      const pathName=(ru?"/ru":"")+"/wow/forever/auction";
      await page.goto(host+pathName,{waitUntil:"domcontentloaded",timeout:60000});
      await page.locator('#fa-profile option[value="'+name+'"]').waitFor({state:"attached",timeout:60000});
      const config=await (await context.request.get(endpoint)).json();
      const faction=config.profiles.find(p=>p.id===name).faction;
      await page.locator("#fa-profile").selectOption("");
      await page.locator("#fa-file").setInputFiles(path.join(directory,"profiles",file));
      await page.locator("#fa-market").selectOption(String(faction===1?111:113));
      await page.locator("#fa-budget").fill("10000");
      await page.locator("#fa-slots").selectOption("12");
      await page.locator("#fa-mode").selectOption("full");
      const launch = page.waitForResponse(r=>r.url()===endpoint && r.request().method()==="POST");
      const started=Date.now();
      await page.locator('form button[type="submit"]').click();
      const res=await launch, job=await res.json();
      assert.equal(res.status(),202,JSON.stringify(job));
      await page.locator("#auction-results").waitFor();
      const url=endpoint+"?id="+job.id;
      const stranger=await browser.newContext();
      await stranger.request.get(endpoint);
      try { assert.equal((await stranger.request.get(url)).status(),404); } finally { await stranger.close(); }
      await page.reload({waitUntil:"domcontentloaded"});
      await page.locator("#auction-results").waitFor({timeout:45000});
      const stages = new Set();
      let snapshot,early=false;
      for (;;) {
        assert(Date.now()-started<40*60*1000,"Site search did not finish in 40 minutes");
        const response=await context.request.get(url);
        if(response.status()===503) { await page.waitForTimeout(1200); continue; }
        assert(response.ok(),"Could not read the private job");
        snapshot = await response.json();
        stages.add(snapshot.stage??snapshot.state);
        if(snapshot.state==="running" && snapshot.bestDps) early=true;
        if(!["running","queued"].includes(snapshot.state)) break;
        await page.waitForTimeout(1000);
      }
      assert.equal(snapshot.state,"done",JSON.stringify(snapshot));
      assert(snapshot.domainExhausted);
      const measured=snapshot.weights;
      assert.equal(measured.length,78);
      assert.equal(new Set(measured.map(w=>w.stat)).size,39);
      assert(measured.every(w=>w.pairedFights===96 && w.ranges.length===2));
      assert(snapshot.engineRevision && snapshot.weightProfile);
      assert.equal(snapshot.weightFights,7584);
      const results=page.locator("#auction-results");
      await results.getByText(ru?"Проверены все допустимые сочетания.":"All eligible combinations checked.",{exact:false}).waitFor();
      if(snapshot.bestDps?.changes?.length) await results.getByText(snapshot.bestDps.changes[0].name,{exact:false}).first().waitFor();
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth+1),false,"Horizontal overflow");
      assert.deepEqual(errors,[]);
      snapshot.browser={lang:ru?"ru":"en",viewport:page.viewportSize(),seconds:(Date.now()-started)/1000,stages:[...stages],early};
      await writeFile(path.join(directory,"results",file),JSON.stringify(snapshot,null,2));
      if(index<2) {
        await page.evaluate(()=>document.fonts.ready);
        await results.screenshot({path:path.join(directory,"results",name+".png")});
      }
      console.log(name, snapshot.scored, snapshot.bestDps?.dps, snapshot.bestValue?.gainPerGold, snapshot.browser.seconds);
    } finally { await context.close(); }
  }
} finally { await browser.close(); }
