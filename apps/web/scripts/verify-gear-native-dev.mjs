// Restore a DEV mixed job in both locales. Guest state stays in memory.
import assert from "node:assert/strict";
import {readFileSync,mkdirSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {gunzipSync} from "node:zlib";
import {chromium} from "playwright";

const output=process.argv[2],sets=process.argv[3]==="--sets";
const slots=sets?[5,10]:[1,10];
assert(output,"Specify an output directory");
mkdirSync(output,{recursive:true});
const host="https://dev.wowarcana.com",endpoint=host+"/api/wow/forever/auction";
const browser=await chromium.launch();
try {
  const context=await browser.newContext({reducedMotion:"reduce"}),api=context.request;
  if(process.argv[3]==="--restore-guest"){
    const state=JSON.parse(readFileSync(0,"utf8"));
    assert(state.length===1&&state[0].domain===new URL(host).hostname&&state[0].path===new URL(endpoint).pathname);
    await context.addCookies(state);
  }
  const opts=await (await api.get(endpoint)).json();
  assert(!opts.signedIn&&!opts.saved.length);
  let id=opts.latest;
  if(process.argv[3]!=="--restore-guest"){
    assert(!id);
    const file=new URL("../../../scripts/forever-auction/reference/controls.json.gz",import.meta.url);
    const profile=JSON.parse(gunzipSync(readFileSync(file)))["mage-fire"];
    // Match market_jobs.demos including the profession required by Robe of the Archmage.
    Object.assign(profile.raid.parties[0].players[0],{profession1:"Engineering",profession2:"Tailoring"});
    const gear=profile.raid.parties[0].players[0].equipment.items;
    for(const slot of slots)gear[slot]={};
    if(sets)gear[4]={id:14626};
    const post=await api.post(endpoint,{headers:{Origin:host},data:{profile,source:"combined",house:111,
      budgetGold:sets?1:100000,mode:"quick",locations:sets?["scholomance"]:["scholomance","dire-maul"],slots}});
    assert.equal(post.status(),202);
    id=(await post.json()).id;
  }
  assert(id);
  let job;
  const deadline=Date.now()+600000;
  do{
    const reply=await api.get(endpoint+"?id="+encodeURIComponent(id));
    assert(reply.ok());
    job=await reply.json();
    if(job.state==="done")break;
    assert(["queued","running"].includes(job.state));
    await new Promise(resolve=>setTimeout(resolve,2000));
  }while(Date.now()<deadline);
  assert.equal(job.state,"done");
  assert.equal(job.source,"combined");
  assert.deepEqual(job.slots,slots);
  if(sets){
    assert.equal(job.budgetCopper,10000);
    assert.deepEqual(job.locations,["scholomance"]);
    assert(job.setEffects?.bestValue?.gained.some(b=>b.id===122&&b.count===2));
    assert(job.bestValue.copper>0&&job.bestValue.copper<=job.budgetCopper);
    assert.deepEqual(job.bestValue.changes.map(c=>c.acquisition),["loot","market"]);
    const guest=await browser.newContext();
    assert((await guest.request.get(endpoint)).ok());
    assert.equal((await guest.request.get(endpoint+"?id="+encodeURIComponent(id))).status(),404);
    await guest.close();
  }else assert.notDeepEqual(job.native.changes,job.nativeValue.changes);
  const rows=[];
  for(const lang of ["ru","en"])for(const width of [390,1440]){
    const page=await context.newPage(),errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    await page.setViewportSize({width,height:width===390?844:960});
    await page.goto(host+(lang==="ru"?"/ru":"")+"/wow/forever/auction",{waitUntil:"domcontentloaded"});
    if(!rows.length)await page.getByRole("button",{name:"Отклонить"}).click({timeout:15000});
    const result=page.locator("#auction-results");
    const views={};
    for(const [key,check] of [["dps",job.native],["value",job.nativeValue]]){
      const view=result.locator('[data-native-check="'+key+'"]');
      await view.waitFor({timeout:30000});
      if(sets){
        const label=key==="dps"?"bestDps":"bestValue",effect=job.setEffects[label];
        const panel=result.locator('[data-set-effect="'+key+'"]');
        assert.equal(await panel.count(),effect?1:0);
        if(!effect){views[key]=null;continue;}
        assert.deepEqual(check,{unsupported:true});
        assert(Math.abs(job[label].gain-effect.gain-effect.withoutGain)<1e-8);
        assert.equal(await panel.getAttribute("open"),null);
        await panel.locator("summary").press("Enter");
        const lines=await panel.locator("p").allTextContents();
        const signed=n=>(n>0?"+":"")+n.toLocaleString(lang,{maximumFractionDigits:2});
        assert(lines.some(line=>line.includes("Necropile Raiment ×2")));
        assert(lines.some(line=>line.endsWith(signed(effect.withoutGain)+" DPS")));
        assert.equal(await panel.evaluate(el=>el.scrollWidth-el.clientWidth),0);
        views[key]=lines;
        continue;
      }
      assert.equal(check.preset,"mage-fire");
      assert.equal(check.iterations,750);
      assert.equal(await view.getAttribute("open"),null);
      await view.locator("summary").press("Enter");
      const content=await view.innerText();
      const fmt=n=>n.toLocaleString(lang,{maximumFractionDigits:2});
      const line=fmt(check.baseline)+" → "+fmt(check.dps)+" DPS · Δ "+fmt(check.gain)+" ± "+fmt(check.standardError);
      assert(content.includes(line)&&content.includes(check.preset)&&content.includes("750"));
      assert(content.includes(lang==="ru"?"своя экипировка и ротация":"its own gear and rotation"));
      assert.equal(await view.evaluate(el=>el.scrollWidth-el.clientWidth),0);
      views[key]={line,gain:check.gain,changes:check.changes};
    }
    await page.evaluate(()=>document.fonts.ready.then(()=>true));
    const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
    assert.equal(overflow,0);
    // Keep the sticky navigation outside the captured results on short screens.
    await page.evaluate(()=>window.scrollTo({top:0,behavior:"instant"}));
    const box=await result.boundingBox();
    assert(box&&box.y>100);
    await page.screenshot({fullPage:true,clip:box,path:join(output,(sets?"forever-set-market-":"forever-native-")+lang+"-"+width+".png")});
    assert.deepEqual(errors,[]);
    rows.push({lang,width,views,overflow,errors});
    await page.close();
  }
  if(sets){
    const fields=["source","locations","slots","mode","engineRevision","revision","baselineDps","marketUpdated","house","region",
      "budgetCopper","bestDps","bestValue","setEffects","scored","domainExhausted","visited","candidatesPerSlot"];
    const report={rows,foreignGuestHTTP:404,...Object.fromEntries(fields.map(k=>[k,job[k]]))};
    writeFileSync(join(output,"forever-set-market.json"),JSON.stringify(report,null,2)+"\n");
    console.log("PASS set contribution on mixed winners",job.marketUpdated,job.bestValue.copper,Object.keys(job.setEffects));
  }else{
    writeFileSync(join(output,"forever-native-ui.json"),JSON.stringify({rows,revision:job.revision,
    marketUpdated:job.marketUpdated,engine:job.native.revision},null,2)+"\n");
    console.log("PASS both native results, keyboard expansion, localized caveats, four restored views");
  }
}finally{
  await browser.close();
}
