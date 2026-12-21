// One real DEV job, restored from the same anonymous browser in both locales.
import assert from "node:assert/strict";
import {readFileSync,mkdirSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {gunzipSync} from "node:zlib";
import {chromium} from "playwright";

const output=process.argv[2],scenario=process.argv[3]??"--reactive";
const controls={
  "--swine":["razorfen-downs",10760,"paladin-retribution",6,"forever-swine","Hands",3],
  "--wind":["blackrock-depths",11819,"mage-fire",13,"forever-wind","Trinket2",5],
  "--defensive":["blackrock-depths",22255,"warrior-fury",10,"forever-defensive","Finger1",5],
  "--reactive":["alcaz-prison",276742,"paladin-retribution",7,"forever-reactive","Waist",2],
};
assert(Object.hasOwn(controls,scenario),"Unknown gear control");
const [location,item,spec,slot,prefix,wire,count]=controls[scenario];
const reactive=scenario==="--reactive";
assert(output,"Specify an output directory");
mkdirSync(output,{recursive:true});
const host="https://dev.wowarcana.com",endpoint=host+"/api/wow/forever/auction";
const file=new URL("../../../scripts/forever-auction/reference/controls.json.gz",import.meta.url);
const profile=JSON.parse(gunzipSync(readFileSync(file)))[spec];
// Match market_jobs.demos(). The equipped Robe of the Archmage requires Tailoring.
if(spec==="mage-fire")Object.assign(profile.raid.parties[0].players[0],{profession1:"Engineering",profession2:"Tailoring"});
profile.raid.parties[0].players[0].equipment.items[slot]={};
const browser=await chromium.launch();
try {
  const context=await browser.newContext({reducedMotion:"reduce"}),api=context.request;
  const opts=await (await api.get(endpoint)).json();
  assert(!opts.latest&&!opts.saved.length);
  const post=await api.post(endpoint,{headers:{Origin:host},data:{profile,source:"loot",mode:"full",locations:[location],slots:[slot]}});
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
  assert.equal(change.slot,wire);
  assert.equal(job.domainExhausted,true);
  assert.equal(job.scored,count);
  if(reactive)assert.equal(job.native.noIncomingMelee,true);
  assert.deepEqual(job.native.changes,{[wire.toLowerCase()]:item});
  assert.equal(job.native.iterations,750);
  assert(job.native.gain>1.96*job.native.standardError);
  const rows=[];
  for(const lang of ["ru","en"])for(const width of [390,1440]){
    const page=await context.newPage(),errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    await page.setViewportSize({width,height:width===390?844:960});
    await page.goto(host+(lang==="ru"?"/ru":"")+"/wow/forever/auction",{waitUntil:"domcontentloaded"});
    const decline=page.getByRole("button",{name:lang==="ru"?"Отклонить":"Decline"});
    if(!rows.length)await decline.click({timeout:15000});
    const result=page.locator("#auction-results");
    const view=result.locator('[data-native-check="dps"]');
    await view.locator("summary").press("Enter");
    await view.locator("[data-native-profile]").waitFor();
    const text=await view.innerText();
    if(!reactive)assert(text.includes(lang==="ru"?"У примера своя экипировка":"This preset uses its own gear"));
    else assert(text.includes(lang==="ru"?"эффекты от входящих ударов и блокирования не срабатывают":
      "effects triggered by hits taken or blocks are inactive"));
    assert(text.includes("750"));
    assert(text.includes(job.native.gain.toLocaleString(lang,{maximumFractionDigits:2})));
    await result.locator("article [role=img] img").last().evaluate(async img=>{
      await img.decode();
      if(!img.naturalWidth)throw Error("Missing item icon");
    });
    const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
    assert.equal(overflow,0);
    await result.screenshot({path:join(output,prefix+"-"+lang+"-"+width+".png")});
    assert.deepEqual(errors,[]);
    rows.push({lang,width,text,overflow,errors});
    await page.close();
  }
  writeFileSync(join(output,prefix+"-dev.json"),JSON.stringify({rows,winner,baseline:job.baselineDps,
    revision:job.revision,engine:job.engineRevision,native:job.native},null,2)+"\n");
  console.log("PASS",prefix,"item icon and four restored views");
}finally{
  await browser.close();
}
