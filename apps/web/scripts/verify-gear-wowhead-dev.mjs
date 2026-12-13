import {checkWowhead} from "./gear-wowhead-expectation.mjs";
// One real guest search, four views. Do not persist the visitor cookie or job identifier.
import assert from "node:assert/strict";
import {mkdirSync,readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {gunzipSync} from "node:zlib";
import {setTimeout as delay} from "node:timers/promises";
import {chromium} from "playwright";

const output=process.argv[2];
assert(output);
mkdirSync(output,{recursive:true});
const host="https://dev.wowarcana.com",endpoint=host+"/api/wow/forever/auction";
const file=new URL("../../../scripts/forever-auction/reference/controls.json.gz",import.meta.url);
const profile=JSON.parse(gunzipSync(readFileSync(file)))["mage-fire"];
const player=profile.raid.parties[0].players[0];
Object.assign(player,{profession1:"Engineering",profession2:"Tailoring"});
player.equipment.items[1]={id:6723};
const browser=await chromium.launch();
const rows=[];
try{
  const context=await browser.newContext({reducedMotion:"reduce"}),api=context.request;
  assert(!(await (await api.get(endpoint)).json()).latest);
  const post=await api.post(endpoint,{headers:{Origin:host},
    data:{profile,source:"loot",mode:"full",locations:["scholomance"],slots:[1]}});
  assert.equal(post.status(),202);
  const {id}=await post.json();
  const url=endpoint+"?id="+encodeURIComponent(id);
  const until=Date.now()+600000;
  let job;
  do{
    await delay(2000);
    const res=await api.get(url);
    assert.equal(res.status(),200);
    job=await res.json();
  }while(["queued","running"].includes(job.state)&&Date.now()<until);
  assert.equal(job.state,"done");
  const other=await browser.newContext();
  assert.equal((await other.request.get(url)).status(),403);
  assert.equal((await other.request.get(endpoint)).status(),200);
  assert.equal((await other.request.get(url)).status(),404);
  await other.close();
  for(const lang of ["ru","en"])for(const width of [390,1440]){
    const page=await context.newPage(),errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    await page.setViewportSize({width,height:width===390?844:960});
    await page.goto(host+(lang==="ru"?"/ru":"")+"/wow/forever/auction",{waitUntil:"domcontentloaded"});
    if(!rows.length)await page.getByRole("button",{name:"Отклонить"}).click({timeout:15000});
    const result=page.locator("#auction-results"),rate=result.locator("[data-drop-rate]");
    await rate.waitFor({timeout:30000});
    await page.evaluate(()=>document.fonts.ready);
    const times=result.locator("[data-drop-times]");
    const {label,estimate,observed}=await checkWowhead(job,rate,times,lang);
    await page.evaluate(()=>Promise.all([...document.querySelectorAll("#auction-results img")].map(i=>i.decode())));
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
    assert.equal(await result.evaluate(e=>e.scrollWidth-e.clientWidth),0);
    assert.deepEqual(errors,[]);
    const image="wowhead-"+lang+"-"+width+".png";
    await result.screenshot({path:join(output,image),animations:"disabled"});
    rows.push({lang,width,label,observed,estimate,image});
    await page.close();
    console.log("PASS",lang,width,label,estimate);
  }
  writeFileSync(join(output,"dev.json"),JSON.stringify({rows,item:13960,npc:10506,withoutCookieHTTP:403,foreignGuestHTTP:404},null,2));
}finally{await browser.close();}
