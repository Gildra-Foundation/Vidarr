// Four independent real guest jobs. Persist only public item data and measurements.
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
const browser=await chromium.launch();
const rows=[];
const only=process.argv[3];
if(only)assert(["11808","9492","3456","13382"].includes(only));
try{
  for(const [item,slot,count,start,end] of [
    [11808,0,4,"590–990","236–396"],[9492,0,3,"189–209","567–627"],
    [3456,13,90,"180","90"],[13382,13,2,"170–278","340–556"],
  ]){
    if(only&&String(item)!==only)continue;
    const profile=JSON.parse(gunzipSync(readFileSync(file)))["warrior-fury"];
    profile.raid.parties[0].players[0].equipment.items[slot]={id:item};
    const context=await browser.newContext({reducedMotion:"reduce"}),api=context.request;
    assert(!(await (await api.get(endpoint)).json()).latest);
    const post=await api.post(endpoint,{headers:{Origin:host},
      data:{profile,source:"loot",mode:"full",locations:["blackrock-depths"],slots:[slot]}});
    assert.equal(post.status(),202);
    const {id}=await post.json();
    const until=Date.now()+600000;
    let job;
    do{
      await delay(2000);
      const res=await api.get(endpoint+"?id="+encodeURIComponent(id));
      assert.equal(res.status(),200);
      job=await res.json();
    }while(["queued","running"].includes(job.state)&&Date.now()<until);
    assert.equal(job.state,"done");
    const [change]=job.bestDps.changes;
    assert.equal(change?.oldItem?.id,item);
    console.log(item,change.item.id,job.simulationFights);
    for(const lang of ["ru","en"])for(const width of [390,1440]){
      const page=await context.newPage(),errors=[];
      page.on("pageerror",error=>errors.push(error.message));
      await page.setViewportSize({width,height:width===390?844:960});
      await page.goto(host+(lang==="ru"?"/ru":"")+"/wow/forever/auction",{waitUntil:"domcontentloaded"});
      if(lang==="ru"&&width===390)await page.getByRole("button",{name:"Отклонить"}).click({timeout:15000});
      const result=page.locator("#auction-results"),panel=result.locator('[data-use-preview="'+item+'"]');
      await panel.waitFor({timeout:30000});
      await page.evaluate(()=>document.fonts.ready);
      const summary=panel.locator("summary"),input=panel.locator("input"),note=panel.locator("output");
      assert(!(await input.isVisible()));
      const before=await result.innerText();
      await summary.press("Enter");
      assert((await note.innerText()).includes(start));
      for(const value of ["","-1","1.5",item===11808?"11":"86401"]){
        await input.fill(value);
        assert.equal(await input.getAttribute("aria-invalid"),"true");
      }
      await input.fill(String(count));
      const text=await note.innerText();
      assert(text.includes(end));
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
      assert.equal(await result.evaluate(e=>e.scrollWidth-e.clientWidth),0);
      const image=[item,lang,width].join("-")+".png";
      await result.screenshot({path:join(output,image),animations:"disabled"});
      await summary.press("Enter");
      assert.equal(await result.innerText(),before);
      assert.deepEqual(errors,[]);
      rows.push({item,replacement:change.item.id,fights:job.simulationFights,lang,width,count,text,image});
      writeFileSync(join(output,"views.json"),JSON.stringify(rows,null,2));
      await page.close();
      console.log("PASS",item,lang,width);
    }
    await context.close();
  }
}finally{await browser.close();}
