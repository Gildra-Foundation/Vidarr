// One real DEV job, restored from the same anonymous browser in both locales.
import assert from "node:assert/strict";
import {readFileSync,mkdirSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {gunzipSync} from "node:zlib";
import {chromium} from "playwright";

const output=process.argv[2],location="shapers-terrace",item=280026;
const samples={"262297/280026":[50.4,1368,7],"261993/280026":[45.5,22,11,1],"272561/280026":[14.9,1390,8]};
assert(output,"Specify an output directory");
mkdirSync(output,{recursive:true});
const host="https://dev.wowarcana.com",endpoint=host+"/api/wow/forever/auction";
const file=new URL("../../../scripts/forever-auction/reference/controls.json.gz",import.meta.url);
const profile=JSON.parse(gunzipSync(readFileSync(file)))["hunter-marksmanship"];
profile.raid.parties[0].players[0].equipment.items[6]={};
const browser=await chromium.launch();
try {
  const context=await browser.newContext({reducedMotion:"reduce"}),api=context.request;
  const opts=await (await api.get(endpoint)).json();
  assert(!opts.latest&&!opts.saved.length);
  const post=await api.post(endpoint,{headers:{Origin:host},data:{profile,source:"loot",mode:"full",locations:[location],slots:[6]}});
  assert.equal(post.status(),202);
  const {id}=await post.json();
  let job;
  const deadline=Date.now()+420000;
  do {
    await new Promise(resolve=>setTimeout(resolve,2000));
    const reply=await api.get(endpoint+"?id="+id);
    assert(reply.ok());
    job=await reply.json();
  }while(["queued","running"].includes(job.state)&&Date.now()<deadline);
  assert.equal(job.state,"done");
  const winner=job.bestDps;
  assert.equal(winner.changes.length,1);
  assert(winner.gain>1.96*winner.gainStandardError&&winner.copper===0);
  const [change]=winner.changes;
  assert.deepEqual(change.oldItem,{});
  assert.equal(change.item.id,item);
  assert.equal(change.slot,"Hands");
  assert.deepEqual(change.sources.map(s=>[s.location,s.npcId]),[[location,262297],[location,261993],[location,272561]]);
  assert.deepEqual(job.observedRates,{[location]:{source:location,samples}});
  assert.equal(job.domainExhausted,true);
  assert.equal(job.scored,2);
  const rows=[];
  for(const lang of ["ru","en"])for(const width of [390,1440]){
    const page=await context.newPage(),errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    await page.setViewportSize({width,height:width===390?844:960});
    await page.goto(host+(lang==="ru"?"/ru":"")+"/wow/forever/auction",{waitUntil:"domcontentloaded"});
    const decline=page.getByRole("button",{name:lang==="ru"?"Отклонить":"Decline"});
    if(!rows.length)await decline.click({timeout:15000});
    const result=page.locator("#auction-results");
    const flag=result.locator("[data-rare-kill]");
    const rate=result.locator("[data-drop-rate]");
    await rate.first().waitFor({timeout:30000});
    assert.equal(await rate.count(),3);
    assert.equal((await flag.innerText()).trim(),lang==="ru"?"Редкий · за убийство":"Rare · per kill");
    for(const src of change.sources){
      const [percent,,section]=samples[src.npcId+"/"+item];
      const link=result.locator(`[data-drop-rate][href="https://www.neverff.com/wow-forever/dungeons/${location}#boss-${section}"]`);
      assert.equal(await link.innerText(),percent.toLocaleString(lang)+"%");
      assert((await link.locator("..").innerText()).includes(src.boss));
    }
    const times=result.locator("[data-drop-times]");
    await times.locator("summary").press("Enter");
    const input=times.locator("label").filter({hasText:"King Op"}).locator("input"),estimate=times.locator("li b");
    assert.equal(await times.locator("input").count(),3);
    assert((await times.innerText()).includes(lang==="ru"?"включая заходы без босса":"including runs without a spawn"));
    assert.equal(await estimate.count(),0);
    await input.fill("25");
    await estimate.waitFor();
    assert((await estimate.locator("..").innerText()).includes("King Op"));
    const minutes=Number((await estimate.innerText()).replace(",",".").match(/\d+(?:\.\d+)?/)[0]);
    assert.equal(minutes,54.9);
    const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
    assert.equal(overflow,0);
    await result.screenshot({path:join(output,"forever-terrace-"+lang+"-"+width+".png")});
    await input.clear();
    assert.equal(await estimate.count(),0);
    assert.deepEqual(errors,[]);
    rows.push({lang,width,minutes,overflow,errors});
    await page.close();
  }
  writeFileSync(join(output,"forever-terrace-dev.json"),JSON.stringify({rows,winner,baseline:job.baselineDps,
    revision:job.revision,engine:job.engineRevision,observedRates:job.observedRates},null,2)+"\n");
  console.log("PASS","Terrace","boss, source, empty duration, time estimate and four restored views");
}finally{
  await browser.close();
}
