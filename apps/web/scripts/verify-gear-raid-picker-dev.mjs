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
const setCheck=process.argv.includes("--set");
const unknown=process.argv.includes("--unknown");
assert(!(unknown&&setCheck));
const slot=setCheck?12:5;
const expected=unknown?278928:setCheck?17064:279047;
player.equipment.items[slot]={};
if(setCheck)player.equipment.items[13]={id:278476};
const browser=await chromium.launch();
const rows=[];
try{
  const context=await browser.newContext({reducedMotion:"reduce"}),api=context.request;
  assert(!(await (await api.get(endpoint)).json()).latest);
  const post=await api.post(endpoint,{headers:{Origin:host},
    data:{profile,source:"loot",mode:"full",locations:[unknown?"barrow-deeps":"onyxias-lair"],slots:[slot]}});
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
    const result=page.locator("#auction-results");
    const change=job.bestDps.changes[0];
    assert.equal(change.item.id,expected);
    if(setCheck){
      assert.deepEqual(job.setEffects.bestDps.gained.map(b=>[b.id,b.count]),[[241,2]]);
      assert(job.setEffects.bestDps.gain>0);
      assert(job.records[expected].description[lang]);
    }
    assert.equal(change.sources[0].boss,unknown?"Well of Sorrow":"Onyxia");
    const link=result.locator('a[href="'+change.sources[0].evidence+'"]').first();
    await link.waitFor({timeout:30000});
    const icon=result.locator('img').first();
    await icon.waitFor();
    if(unknown){
      assert.deepEqual(job.observedRates,{});
      assert.equal(await result.locator("[data-drop-rate],[data-drop-times]").count(),0);
      assert((await result.innerText()).includes(lang==="ru"?"Шанс пока неизвестен":"Drop rate unknown"));
    }else{
      assert((await icon.getAttribute("src")).includes(setCheck?"inv_misc_monsterscales_15":"inv_bracer_cloth_raidwarlockhyjalc60_d_01"));
      const rate=result.locator("[data-drop-rate]");
      assert.equal(await rate.count(),1);
      assert.equal(await rate.getAttribute("href"),"https://www.60.tools/raids/onyxia-s-lair#reported-onyxia");
      assert((await rate.innerText()).includes(setCheck?"(3/53)":"(2/53)"));
      assert((await rate.innerText()).includes(((setCheck?3:2)*100/53).toLocaleString(lang,{maximumFractionDigits:2})+"%"));
      assert.equal(Object.keys(job.observedRates["onyxias-lair"].raid).length,1);
    }
    await page.evaluate(()=>document.fonts.ready);
    await page.evaluate(()=>Promise.all([...document.querySelectorAll("#auction-results img")].map(i=>i.decode())));
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
    assert.equal(await result.evaluate(e=>e.scrollWidth-e.clientWidth),0);
    assert.deepEqual(errors,[]);
    const image="raid-"+lang+"-"+width+".png";
    await result.screenshot({path:join(output,image),animations:"disabled"});
    await icon.hover();
    await page.getByText(change.name,{exact:true}).filter({visible:true}).first().waitFor({timeout:6000});
    if(setCheck){
      await page.getByText(job.records[expected].description[lang],{exact:true}).filter({visible:true}).first().waitFor({timeout:6000});
      await page.keyboard.press("Escape");
    }
    await page.locator("#fa-source").selectOption("loot");
    const names=[];
    for(const key of ["barrow-deeps","hyjal-summit","onyxias-lair"]){
      const box=page.locator("#fa-location-"+key);
      await box.focus();
      await box.press("Space");
      assert(await box.isChecked());
      names.push(await box.evaluate(e=>e.closest("label")?.textContent || document.querySelector("label[for="+e.id+"]")?.textContent));
    }
    assert.deepEqual(errors,[]);
    rows.push({lang,width,names,image});
    await page.close();
    console.log("PASS",lang,width,names);
  }
  writeFileSync(join(output,"dev.json"),JSON.stringify({rows,item:expected,npc:unknown?259866:10184,withoutCookieHTTP:403,foreignGuestHTTP:404},null,2));
}finally{await browser.close();}
