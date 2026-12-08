// Two independent DEV guests, identical gear and location, different faction.
import assert from "node:assert/strict";
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {gunzipSync} from "node:zlib";
import {chromium} from "playwright";

const output=process.argv[2];
assert(output,"Specify an existing evidence directory");
const host="https://dev.wowarcana.com",endpoint=host+"/api/wow/forever/auction";
const file=new URL("../../../scripts/forever-auction/reference/controls.json.gz",import.meta.url);
const href="https://azeroth.wiki/forever/items/nordic-longshank";
const counts={"6906/9401":{seen:371,kills:766,href}};
const browser=await chromium.launch();
const rows=[];
try{
  for(const race of ["RaceOrc","RaceHuman"]){
    const horde=race==="RaceOrc";
    const context=await browser.newContext({reducedMotion:"reduce"}),api=context.request;
    assert(!(await (await api.get(endpoint)).json()).latest);
    const profile=JSON.parse(gunzipSync(readFileSync(file)))["rogue-combat"];
    const player=profile.raid.parties[0].players[0];
    player.race=race;
    player.equipment.items[15]={};
    const post=await api.post(endpoint,{headers:{Origin:host},data:{profile,source:"loot",mode:"full",locations:["uldaman"],slots:[15]}});
    assert.equal(post.status(),202);
    const {id}=await post.json();
    let job;
    const end=Date.now()+720000;
    do{
      await new Promise(resolve=>setTimeout(resolve,2000));
      const response=await api.get(endpoint+"?id="+id);
      assert(response.ok());
      job=await response.json();
    }while(["queued","running"].includes(job.state)&&Date.now()<end);
    assert.equal(job.state,"done");
    assert.equal(job.domainExhausted,true);
    assert.deepEqual(job.observedRates,horde?{uldaman:{source:"uldaman",samples:{},counts}}:{});
    assert.equal(job.bestDps.changes.length,horde?1:0);
    if(horde)assert.equal(job.bestDps.changes[0].item.id,9401);
    const views=[];
    for(const lang of ["ru","en"])for(const width of [390,1440]){
      const page=await context.newPage(),errors=[];
      page.on("pageerror",error=>errors.push(error.message));
      await page.setViewportSize({width,height:width===390?844:960});
      await page.goto(host+(lang==="ru"?"/ru":"")+"/wow/forever/auction",{waitUntil:"domcontentloaded"});
      if(!views.length)await page.getByRole("button",{name:lang==="ru"?"Отклонить":"Decline"}).click({timeout:15000});
      const result=page.locator("#auction-results"),times=result.locator("[data-drop-times]");
      const rate=result.locator("[data-drop-rate]");
      let minutes=null,interval=null,raw=null,percent=null;
      if(horde){
        await rate.waitFor({timeout:30000});
        assert.equal(await rate.getAttribute("href"),href);
        percent=await rate.innerText();
        assert.equal(percent,lang==="ru"?"48,43%":"48.43%");
        assert((await result.innerText()).includes(lang==="ru"?"Бейлог":"Baelog"));
        await times.locator("summary").press("Enter");
        const input=times.locator("input"),estimate=times.locator("li b");
        assert.equal(await estimate.count(),0);
        raw=await times.locator("[data-drop-counts]").innerText();
        interval=await times.locator("[data-drop-interval]").innerText();
        assert.equal(raw,lang==="ru"?"Выпадения 371 / 766":"Drops 371 / 766");
        assert.equal(interval,lang==="ru"?"95%-й доверительный интервал · 44,911–51,971%":"95% confidence interval · 44.911–51.971%");
        for(const value of ["0","1441","2.5"]){
          await input.fill(value);
          assert.equal(await estimate.count(),0);
        }
        await input.fill("25");
        await estimate.waitFor();
        minutes=Number((await estimate.innerText()).replace(",",".").match(/\d+(?:\.\d+)?/)[0]);
        assert.equal(minutes,51.6);
      }else{
        await result.getByText(lang==="ru"?"В проверенных сборках прирост DPS не подтверждён.":"No confirmed DPS gain in the tested loadouts.",{exact:true}).waitFor();
        assert.equal(await rate.count(),0);
        assert.equal(await times.count(),0);
      }
      await page.evaluate(()=>document.fonts.ready);
      const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
      assert.equal(overflow,0);
      await result.screenshot({path:join(output,"forever-counts-"+race+"-"+lang+"-"+width+".png"),animations:"disabled"});
      if(horde){
        await times.locator("input").clear();
        assert.equal(await times.locator("li b").count(),0);
      }
      assert.deepEqual(errors,[]);
      views.push({lang,width,percent,raw,interval,minutes,overflow,errors});
      await page.close();
      console.log("PASS",race,lang,width);
    }
    const fields=["engineRevision","revision","baselineDps","bestDps","slots","locations","mode","domainExhausted",
      "visited","domainSize","scored","simulationFights","observedRates"];
    rows.push({race,views,...Object.fromEntries(fields.map(k=>[k,job[k]]))});
    await context.close();
  }
  writeFileSync(join(output,"forever-counts-dev.json"),JSON.stringify(rows,null,2)+"\n");
}finally{await browser.close()}
