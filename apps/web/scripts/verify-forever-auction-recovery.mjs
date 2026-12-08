// Prove cancellation, price-bound results and calibration reuse through one normal browser session.
import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { chromium } from "playwright";

const directory=path.resolve(process.argv[2]);
const site="https://dev.wowarcana.com", api=site+"/api/wow/forever/auction";
const browser=await chromium.launch();
const context=await browser.newContext({locale:"ru-RU",reducedMotion:"reduce"});
try {
  const page=await context.newPage();
  await page.goto(site+"/ru/wow/forever",{waitUntil:"domcontentloaded"});
  await page.getByRole("link",{name:/Подбор экипировки с аукциона/}).click();
  await page.locator('#fa-profile option[value="mage-fire"]').waitFor({state:"attached",timeout:60000});
  await page.locator("#fa-profile").selectOption("mage-fire");
  await page.locator("#fa-market").selectOption("111");
  const invalid=await context.request.post(api,{data:{demo:"mage-fire",house:113,budgetGold:10000,mode:"full"}});
  assert.equal(invalid.status(),400);
  const badOrigin=await context.request.post(api,{headers:{Origin:"https://invalid.example"},data:{}});
  assert.equal(badOrigin.status(),403);
  const read=id=>context.request.get(api+"?id="+id).then(async r=>r.status()===503?{}:r.json());
  const start=async mode=>{
    await page.getByRole("button",{name:"Выбрать все слоты"}).click();
    await page.locator("#fa-mode").selectOption(mode);
    const sent=page.waitForResponse(r=>r.url()===api && r.request().method()==="POST");
    await page.getByRole("button",{name:"Подобрать экипировку"}).click();
    const res=await sent;
    assert.equal(res.status(),202);
    return (await res.json()).id;
  };
  const full=await start("full");
  let j;
  const cutoff=Date.now()+30*60*1000;
  do {
    assert(Date.now()<cutoff,"Full search did not produce an early recommendation");
    j=await read(full);
    assert(!["error","interrupted","done"].includes(j.state),j.reason);
    if(!(j.bestDps && j.scored>0 && j.stage==="simulate")) await page.waitForTimeout(1000);
  } while(!(j.bestDps && j.scored>0 && j.stage==="simulate"));
  await page.locator("#auction-results").getByRole("button",{name:"Остановить"}).click();
  await page.locator("#auction-results").getByText("Поиск не завершён.",{exact:false}).waitFor();
  const stopped=await read(full);
  assert(stopped.state==="cancelled" && stopped.bestDps && !stopped.domainExhausted);
  await page.reload({waitUntil:"domcontentloaded"});
  await page.locator("#auction-results").getByText("Поиск не завершён.",{exact:false}).waitFor();
  await page.locator("#fa-profile").selectOption("mage-fire");
  await page.locator("#fa-market").selectOption("111");
  assert(stopped.canResume);
  const resumed=page.waitForResponse(r=>r.url()===api && r.request().method()==="POST");
  await page.getByRole("button",{name:"Продолжить подбор"}).click();
  const response=await resumed;
  assert.equal(response.status(),202);
  const continuation=await response.json();
  assert.notEqual(continuation.id,full);
  assert.equal(continuation.marketUpdated,stopped.marketUpdated);
  do {
    assert(Date.now()<cutoff,"Resumed search did not advance");
    j=await read(continuation.id);
    assert(!["error","interrupted","done"].includes(j.state),j.reason);
    if(!(j.visited>stopped.visited)) await page.waitForTimeout(1000);
  } while(!(j.visited>stopped.visited));
  assert.equal(j.weightProfile,stopped.weightProfile);
  await page.getByRole("button",{name:"Остановить"}).click();
  await page.getByRole("button",{name:"Продолжить подбор"}).waitFor();
  const started=Date.now(),quick=await start("quick");
  do {
    assert(Date.now()-started<40*60*1000,"Quick search timed out");
    j=await read(quick);
    assert(!["error","interrupted","cancelled"].includes(j.state),j.reason);
    if(j.state!=="done") await page.waitForTimeout(1000);
  } while(j.state!=="done");
  assert(j.weightsReused && j.weightFights===0 && j.weights.length===78);
  assert.equal(j.weightProfile,stopped.weightProfile);
  assert(j.weaponWeightsReused && j.weaponWeightFights===0 && j.weaponWeights.length===6);
  assert.equal(stopped.weaponWeightFights,672);
  assert(stopped.curveFights>0 && stopped.statCurves.length>0);
  assert.equal(j.curveProfile,stopped.curveProfile);
  assert.deepEqual(j.statCurves,stopped.statCurves);
  assert(j.curvesReused && j.curveFights===0);
  assert.equal(stopped.cornerFights,768);
  assert.equal(stopped.cornerWeights.length,3);
  assert.equal(j.cornerProfile,stopped.cornerProfile);
  assert.deepEqual(j.cornerWeights,stopped.cornerWeights);
  assert(j.cornersReused && j.cornerFights===0);
  assert.equal(j.visited,72); assert.equal(j.scored+j.cut32+j.cut100,j.visited); assert.equal(j.slots.length,17);
  await page.locator("#auction-results").getByText("Быстрый подбор завершён.").waitFor();
  const report={quick:j,resumed:continuation.id,stop:{scored:stopped.scored,bestDps:stopped.bestDps,bestValue:stopped.bestValue,state:stopped.state},
    seconds:(Date.now()-started)/1000};
  await mkdir(directory,{recursive:true});
  await writeFile(path.join(directory,"recovery.json"),JSON.stringify(report));
  console.log("17 slots",j.scored,j.bestDps.dps,j.bestValue?.gainPerGold,report.seconds);
} finally { await context.close(); await browser.close(); }
