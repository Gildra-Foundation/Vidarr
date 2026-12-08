// One real DEV job, restored from the same anonymous browser in both locales.
import assert from "node:assert/strict";
import {readFileSync,mkdirSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {gunzipSync} from "node:zlib";
import {chromium} from "playwright";

const output=process.argv[2];
assert(output,"Specify an output directory");
mkdirSync(output,{recursive:true});
const host="https://dev.wowarcana.com",endpoint=host+"/api/wow/forever/auction";
const file=new URL("../../../scripts/forever-auction/reference/controls.json.gz",import.meta.url);
const profile=JSON.parse(gunzipSync(readFileSync(file)))["rogue-combat"];
profile.raid.parties[0].players[0].equipment.items[1]={id:6723};
const browser=await chromium.launch();
try {
  const context=await browser.newContext({reducedMotion:"reduce"}),api=context.request;
  const opts=await (await api.get(endpoint)).json();
  assert(!opts.latest&&!opts.saved.length);
  const post=await api.post(endpoint,{headers:{Origin:host},data:{profile,source:"loot",mode:"quick",locations:["blackrock-spire"],slots:[1]}});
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
  assert.equal(change.oldItem.id,6723);
  assert.equal(change.item.id,22340);
  assert.equal(change.slot,"Neck");
  assert.deepEqual(change.sources.map(s=>[s.location,s.npcId]),[["blackrock-spire",16042]]);
  assert.deepEqual(job.observedRates,{"blackrock-spire":{source:"blackrock-spire",samples:{"16042/22340":[27.2,453,18,1]}}});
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
    await flag.waitFor({timeout:30000});
    assert((await result.innerText()).includes(lang==="ru"?"Лорд Вальтхалак":"Lord Valthalak"));
    assert.equal((await flag.innerText()).trim(),lang==="ru"?"Редкий · за убийство":"Rare · per kill");
    const rate=result.locator("[data-drop-rate]");
    assert.equal(await rate.innerText(),lang==="ru"?"27,2%":"27.2%");
    assert.equal(await rate.getAttribute("href"),"https://www.neverff.com/wow-forever/dungeons/blackrock-spire#boss-18");
    const times=result.locator("[data-drop-times]");
    await times.locator("summary").press("Enter");
    const input=times.locator("input"),estimate=times.locator("li b");
    assert((await times.innerText()).includes(lang==="ru"?"включая заходы без босса":"including runs without a spawn"));
    assert.equal(await estimate.count(),0);
    await input.fill("25");
    await estimate.waitFor();
    const minutes=Number((await estimate.innerText()).replace(",",".").match(/\d+(?:\.\d+)?/)[0]);
    assert.equal(minutes,91.9);
    const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
    assert.equal(overflow,0);
    await result.screenshot({path:join(output,"forever-rare-"+lang+"-"+width+".png")});
    await input.clear();
    assert.equal(await estimate.count(),0);
    assert.deepEqual(errors,[]);
    rows.push({lang,width,minutes,overflow,errors});
    await page.close();
  }
  writeFileSync(join(output,"forever-rare-dev.json"),JSON.stringify({rows,winner,baseline:job.baselineDps,
    revision:job.revision,engine:job.engineRevision,observedRates:job.observedRates},null,2)+"\n");
  console.log("PASS rare boss, conditional rate, empty duration, time per kill and four restored views");
}finally{
  await browser.close();
}
