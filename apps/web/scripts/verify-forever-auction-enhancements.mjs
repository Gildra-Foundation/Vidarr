// Dev acceptance with a real hunter export, a bare ranged slot enchant and a one-gold budget.
import assert from "node:assert/strict";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { gunzipSync } from "node:zlib";
import path from "node:path";
import { chromium } from "playwright";

const out=path.resolve(process.argv[2]);
await mkdir(out,{recursive:true});
const controls=new URL("../../../scripts/forever-auction/reference/controls.json.gz",import.meta.url);
const profile=JSON.parse(gunzipSync(await readFile(controls)))["hunter-marksmanship"];
delete profile.raid.parties[0].players[0].equipment.items[16].enchant;
const host="https://dev.wowarcana.com", api=host+"/api/wow/forever/auction";
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
try {
  const context=await browser.newContext({viewport:{width:390,height:844},reducedMotion:"reduce",locale:"en-US"});
  const page=await context.newPage(),errors=[];
  page.on("pageerror",e=>errors.push(String(e)));
  await page.goto(host+"/wow/forever/auction",{waitUntil:"domcontentloaded"});
  await page.locator('#fa-profile option[value="hunter-marksmanship"]').waitFor({state:"attached",timeout:60000});
  await page.locator("#fa-profile").selectOption("");
  await page.locator("#fa-file").setInputFiles({name:"hunter.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify(profile))});
  await page.locator("#fa-market").selectOption("113");
  await page.locator("#fa-budget").fill("1");
  await page.locator("#fa-slots").selectOption("16");
  await page.locator("#fa-mode").selectOption("enhanced");
  await page.locator("#fa-scenario").selectOption("single-target");
  await page.locator("#fa-seconds").fill("30");
  await page.getByText("Compare both winners in other encounters").click();
  for (const name of ["single-target","aoe","execute"]) {
    const el=page.locator("#fa-compare-"+name);
    await el.focus();
    await el.press("Space");
    assert(await el.isChecked());
  }
  const capture=async name=>{
    await page.evaluate(()=>document.fonts.ready);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    assert(await page.locator("form, #auction-results").evaluateAll(nodes=>nodes.every(n=>n.getBoundingClientRect().right<=innerWidth)));
    await page.screenshot({path:path.join(out,name+".png"),fullPage:true,animations:"disabled"});
  };
  await capture("mobile-settings");
  async function submit() {
    const accepted=page.waitForResponse(r=>r.url()===api && r.request().method()==="POST");
    await page.locator('form button[type="submit"]').click();
    const response=await accepted,job=await response.json();
    assert.equal(response.status(),202,JSON.stringify(job));
    const started=Date.now();
    for (;;) {
      assert(Date.now()-started<900000,"Hunter search timed out");
      const r=await context.request.get(api+"?id="+job.id);
      if (r.status()===503) { await page.waitForTimeout(1000); continue; }
      assert.equal(r.status(),200);
      const j=await r.json();
      if(j.state==="done") return j;
      assert(["queued","running"].includes(j.state),j.reason);
      await page.waitForTimeout(900);
    }
  }
  const j=await submit();
  assert(j.enhanced && j.commodityUpdated && j.domainExhausted && j.marketCounts.permanentProducts>0);
  assert.equal(j.primary.fightLengthSeconds,30);
  assert.equal(j.cut32+j.cut100,0);
  assert.equal(j.comparisons.length,3);
  assert.equal(j.iterations,750);
  for(const key of ["bestDps","bestValue"]){
    const row=j[key];
    assert(row && row.copper<=10000 && row.gain>0);
    assert(row.purchases.some(x=>x.enhancement));
    assert(row.changes.some(x=>x.item.enchant && x.enchantName));
    assert.equal(row.purchases.reduce((a,b)=>a+b.copper,0),row.copper);
    assert(j.comparisons.every(c=>Math.abs(c[key].dps-c.baselineDps-c[key].gain)<1e-9));
  }
  await page.getByText("DPS in other encounters").waitFor();
  await page.locator("#auction-results article").first().locator("summary").click();
  await capture("mobile-results");
  const repeat=await submit();
  if(j.marketUpdated===repeat.marketUpdated && j.commodityUpdated===repeat.commodityUpdated){
    assert.equal(repeat.simulationFights,0);
    assert.deepEqual(repeat.bestDps,j.bestDps);
    assert.deepEqual(repeat.bestValue,j.bestValue);
  }
  await page.setViewportSize({width:1440,height:960});
  await page.goto(host+"/ru/wow/forever/auction",{waitUntil:"domcontentloaded"});
  await page.getByText("DPS в других боях").waitFor();
  await capture("desktop-results");
  assert.deepEqual(errors,[]);
  await writeFile(path.join(out,"enhancements.json"),JSON.stringify({j,repeat}));
  console.log(j.scored,j.bestDps.gain,j.bestValue.gainPerGold,j.simulationFights,repeat.simulationFights);
} finally { await browser.close(); }
