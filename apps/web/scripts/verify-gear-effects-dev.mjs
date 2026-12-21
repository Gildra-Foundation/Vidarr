// Public guest searches only. Never write session cookies, profiles or job IDs.
import {chromium} from "playwright";
import {gunzipSync} from "node:zlib";
import {mkdirSync,readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import assert from "node:assert/strict";
import {setTimeout as delay} from "node:timers/promises";

const host="https://dev.wowarcana.com",endpoint=host+"/api/wow/forever/auction";
const out=process.argv[2],before=process.argv.includes("--before");
const phase=before?"before":"after";
mkdirSync(out,{recursive:true});
const controls=JSON.parse(gunzipSync(readFileSync(new URL("../../../scripts/forever-auction/reference/controls.json.gz",import.meta.url))));
const regen=process.argv.includes("--regen");
const pair=process.argv.includes("--pair");
const partial=pair||process.argv.includes("--partial");
assert(!(partial&&regen));
const noteAttr=regen?"data-item-regen":"data-item-effects";
const savedAttr=regen?"data-saved-regen":"data-saved-effects";
const cases=pair?[
  ["corruption",14,14576,"blackmaw-hold",280068,"old","rogue-combat"],
  ["soul",14,13408,"blackmaw-hold",280068,"old","rogue-combat"],
  ["clean",14,null,"blackmaw-hold",280068,null,"rogue-combat"],
]:partial?[
  ["partial",14,14576,"blackmaw-hold",280068,"old","rogue-combat"],
  ["clean",14,null,"blackmaw-hold",280068,null,"rogue-combat"],
]:regen?[
  ["new",10,null,"alcaz-prison",276734,"next","hunter-marksmanship"],
  ["both",10,18315,"alcaz-prison",276734,"both","warrior-fury"],
  ["old",2,6461,"alcaz-prison",276741,"old","rogue-combat"],
  ["life",7,null,"city-of-dalaran",273039,"next","warlock-destruction"],
  ["clean",1,null,"scholomance",13960,null],
]:[
  ["new",2,null,"shadowfang-keep",3748,"next"],
  ["old",1,273457,"scholomance",13960,"old"],
  ["both",0,273645,"gnomeregan",9492,"both"],
  ["outside",1,6723,"scholomance",13960,"old"],
  ["clean",1,null,"scholomance",13960,null],
];
const shots=[],runs=[],ids=[];
const browser=await chromium.launch();
const context=await browser.newContext({reducedMotion:"reduce"}),api=context.request;
const other=await browser.newContext();
const fields=["revision","engineRevision","slots","locations","mode","source","baselineDps","bestDps","native","scored","simulationFights","budgetCopper","domainExhausted"];
if(pair)fields.push("effectRevision");
async function fresh(client){
  const res=await client.get(endpoint,{maxRedirects:0});
  assert.equal(res.status(),200);
  const x=await res.json();
  assert(!x.latest&&!x.signedIn&&!x.saved.length);
}
try {
  await fresh(api);
  await fresh(other.request);
  for(const [name,index,old,location,target,scope,spec="mage-fire"] of cases){
    const profile=structuredClone(controls[spec]);
    const player=profile.raid.parties[0].players[0];
    if(spec==="mage-fire")Object.assign(player,{profession1:"Engineering",profession2:"Tailoring"});
    player.equipment.items[index]=old?{id:old}:{};
    const post=await api.post(endpoint,{headers:{Origin:host},maxRedirects:0,
      data:{profile,source:"loot",mode:"full",slots:[index],locations:[location]}});
    assert.equal(post.status(),202);
    const {id}=await post.json(),url=endpoint+"?id="+encodeURIComponent(id);
    assert.equal((await other.request.get(url)).status(),404);
    ids.push(id);
    const deadline=Date.now()+600000;
    let job;
    do{
      const res=await api.get(url);
      assert.equal(res.status(),200);
      job=await res.json();
      if(job.state==="done")break;
      assert(["running","queued"].includes(job.state));
      await delay(1500);
    }while(Date.now()<deadline);
    assert.equal(job.state,"done");
    assert.deepEqual(job.slots,[index]);
    assert.deepEqual(job.locations,[location]);
    assert(job.domainExhausted&&job.source==="loot"&&job.mode==="full");
    const best=job.bestDps;
    assert(best.gain>1.96*best.gainStandardError&&best.copper===0&&best.changes.length===1);
    assert(Math.abs(best.dps-job.baselineDps-best.gain)<1e-7);
    const [change]=best.changes;
    assert.deepEqual(change.oldItem,old?{id:old}:{});
    assert.deepEqual(change.item,{id:target});
    assert(change.sources.some(s=>s.location===location));
    const data=Object.fromEntries(fields.map(k=>[k,job[k]??null]));
    runs.push({name,data,guestHTTP:404});
    const save=await api.post(endpoint,{headers:{Origin:host},data:{savedId:id,label:location+" "+name}});
    assert(save.ok());
    for(const lang of ["ru","en"])for(const width of [390,1440]){
      const page=await context.newPage(),errors=[];
      page.on("pageerror",error=>errors.push(error.name));
      await page.setViewportSize({width,height:width===390?844:960});
      await page.goto(host+(lang==="ru"?"/ru":"")+"/wow/forever/auction",{waitUntil:"domcontentloaded"});
      if(!shots.length)await page.getByRole("button",{name:"Отклонить"}).click({timeout:15000});
      const result=page.locator("#auction-results"),note=result.locator(`[${noteAttr}]`);
      await result.locator("article [role=img] img").first().waitFor();
      await page.evaluate(()=>document.fonts.ready);
      await page.waitForFunction(count=>[...document.querySelectorAll("#auction-results article [role=img] img")]
        .filter(x=>x.complete&&x.naturalWidth>0).length===count,old?2:1);
      const expected=pair?(before?scope:null):before?null:scope;
      assert.equal(await note.count(),expected?1:0);
      const regenLabel=lang==="ru"?"Расчёт DPS не учитывает восстановление здоровья.":"DPS excludes health regeneration.";
      if(expected){
        assert.equal(await note.getAttribute(noteAttr),expected);
        const wording=lang==="ru"?{next:"новой вещи",old:"надетой вещи",both:"обеих вещей"}:{next:"new item",old:"equipped item",both:"both items"};
        assert((await note.innerText()).includes(regen?regenLabel:wording[scope]));
      }
      const text=expected?await note.innerText():null;
      assert((await result.innerText()).includes(best.gain.toLocaleString(lang,{maximumFractionDigits:2})));
      if(regen&&!before){
        const native=result.locator('[data-native-check="dps"]');
        await native.locator("summary").press("Enter");
        const supported=name!=="life";
        assert.equal(await native.locator("[data-native-profile]").count(),Number(supported));
        if(supported){
          const body=await native.innerText();
          assert(body.includes("750")&&body.includes("Δ")&&body.includes("120"));
        }else assert.equal(data.native.unsupported,true);
      }
      const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
      assert.equal(overflow,0);
      assert.equal(await result.evaluate(el=>el.scrollWidth-el.clientWidth),0);
      const path=join(out,[phase,name,lang,width].join("-"));
      await result.screenshot({path:path+".png",animations:"disabled"});
      const library=page.locator("[data-forever-library]");
      await library.locator("summary").press("Enter");
      await library.locator("#fa-saved-"+id).waitFor();
      const saved=await library.locator(`[${savedAttr}]`).count();
      assert.equal(saved,(pair?!before:before)?0:Math.min(ids.length,cases.length-1));
      const labels=await library.locator(`[${savedAttr}]`).allInnerTexts();
      assert.deepEqual(labels,Array(saved).fill(regen?regenLabel:lang==="ru"?"Эффект не проверен":"Unverified effect"));
      if(name==="clean"){
        for(const pos of [0,cases.length-1])await library.locator("#fa-saved-"+ids[pos]).click();
        const comparison=library.locator("[data-gear-comparison]");
        await comparison.waitFor();
        const body=await comparison.innerText();
        assert.equal(body.includes(regen?regenLabel:partial?(lang==="ru"?"надетой вещи":"equipped item"):lang==="ru"?"новой вещи":"new item"),pair?before:!before);
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
        await library.screenshot({path:path+"-compare.png",animations:"disabled"});
      }
      assert.deepEqual(errors,[]);
      shots.push({name,lang,width,scope:expected,text,saved,labels,overflow,errors});
      await page.close();
    }
    console.log("PASS",name,best.gain,shots.length);
  }
  assert.equal((await (await other.request.get(endpoint)).json()).saved.length,0);
  const file=join(out,phase+".json");
  if(!before){
    const baseline=JSON.parse(readFileSync(join(out,"before.json"))).runs;
    const worker=process.env.EXPECTED_DEV_WORKER;
    if(worker){
      assert.match(worker,/^[0-9a-f]{40}$/);
      for(const row of baseline)row.data.revision=worker;
      if(!regen&&!partial){
        const prior=baseline.find(r=>r.name==="new").data;
        assert.deepEqual(prior.native,{unsupported:true});
        prior.native=JSON.parse(readFileSync(new URL("../../../scripts/fixtures/forever-effect-shoulders.json",import.meta.url)));
      }
      if(regen)for(const {name,data} of runs){
        if(!["new","both"].includes(name))continue;
        const old=baseline.find(r=>r.name===name);
        assert.deepEqual(old.data.native,{unsupported:true});
        assert.equal(data.native.engine,"ForeverSims");
        assert(data.native.unmodeledHealthPer5>0);
        old.data.native=data.native;
      }
    }
    if(pair){
      assert(worker);
      for(const {name,data} of runs){
        const prior=baseline.find(r=>r.name===name).data;
        assert.equal(prior.effectRevision,null);
        assert.equal(data.effectRevision,"9d41fb062cec6ed1998a20ab24d83f02e7c7772e");
        prior.effectRevision=data.effectRevision;
        if(name==="clean")continue;
        assert(data.baselineDps>prior.baselineDps && data.bestDps.gain<prior.bestDps.gain);
        prior.baselineDps=data.baselineDps;
        for(const key of ["gain","gainStandardError","gainPerGold"])prior.bestDps[key]=data.bestDps[key];
      }
    }
    assert.deepEqual(runs,baseline);
  }
  writeFileSync(file,JSON.stringify({runs,shots},null,2)+"\n");
} finally {
  await browser.close();
}
