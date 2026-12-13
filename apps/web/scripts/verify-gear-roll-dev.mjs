// One DEV-only guest search. The same finished job must restore in all four views.
import assert from "node:assert/strict";
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {gunzipSync} from "node:zlib";
import {chromium} from "playwright";

const output=process.argv[2];
assert(output,"Specify an existing report directory");
const host="https://dev.wowarcana.com",endpoint=host+"/api/wow/forever/auction";
const file=new URL("../../../scripts/forever-auction/reference/controls.json.gz",import.meta.url);
const profile=JSON.parse(gunzipSync(readFileSync(file)))["mage-fire"];
const player=profile.raid.parties[0].players[0];
Object.assign(player,{profession1:"Engineering",profession2:"Tailoring"});
player.equipment.items[10]={};
const browser=await chromium.launch();
const rows=[];
try {
  const context=await browser.newContext({reducedMotion:"reduce"});
  let job;
  for(const lang of ["ru","en"])for(const width of [390,1440]){
    const page=await context.newPage(),errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    await page.setViewportSize({width,height:width===390?844:960});
    await page.goto(host+(lang==="ru"?"/ru":"")+"/wow/forever/auction",{waitUntil:"domcontentloaded"});
    await page.locator('#fa-profile option[value="mage-fire"]').waitFor({state:"attached",timeout:60000});
    if(!job){
      await page.getByRole("button",{name:"Отклонить"}).click({timeout:15000});
      await page.locator("#fa-profile").selectOption("");
      await page.locator("#fa-file").setInputFiles({name:"mage.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify(profile))});
      await page.locator("#fa-source").selectOption("loot");
      const toggle=page.locator("#fa-random-properties");
      assert.equal(await toggle.count(),0);
      await page.locator("#fa-location-uldaman").click();
      await toggle.waitFor();
      assert.equal(await toggle.isChecked(),false);
      await toggle.click();
      await page.locator("#fa-slot-10").click();
      await page.locator("#fa-mode").selectOption("full");
      const post=page.waitForResponse(r=>r.url()===endpoint&&r.request().method()==="POST");
      await page.locator("#auction-search button[type=submit]").click();
      const res=await post,request=res.request().postDataJSON();
      assert.equal(res.status(),202);
      assert.equal(request.randomProperties,true);
      assert.deepEqual(request.locations,["uldaman"]);
      assert.deepEqual(request.slots,[10]);
      const {id}=await res.json();
      const end=Date.now()+600000;
      do{
        await page.waitForTimeout(2000);
        const reply=await context.request.get(endpoint+"?id="+id);
        assert(reply.ok());
        job=await reply.json();
      }while(["queued","running"].includes(job.state)&&Date.now()<end);
      assert.equal(job.state,"done");
      assert.equal(job.randomProperties,true);
      assert.equal(job.mode,"full");
      assert.equal(job.domainExhausted,true);
      // Empty slot, 35 rolls, and the already worn second ring (cannot be reused).
      assert.equal(Number(job.domainSize),37);
      assert.equal(job.visited,37);
      assert.equal(job.scored,36);
      assert.deepEqual(job.observedRates,{});
      const w=job.bestDps;
      assert.equal(w.changes.length,1);
      assert(w.gain>1.96*w.gainStandardError&&w.copper===0&&w.purchases.length===0);
      const c=w.changes[0];
      assert.equal(c.item.id,11118);
      assert.equal(c.slot,"Finger1");
      assert(c.item.randomSuffix>0&&c.sources.length===1&&c.sources[0].randomSuffix===c.item.randomSuffix);
      assert(job.native?.unsupported);
      const fields=["revision","mode","domainSize","visited","source","engineRevision","slots","locations","randomProperties","baselineDps","bestDps","native","observedRates","domainExhausted","scored"];
      writeFileSync(join(output,"forever-roll-dev.json"),JSON.stringify(Object.fromEntries(fields.map(k=>[k,job[k]])),null,2)+"\n");
    }
    const change=job.bestDps.changes[0],roll=change.item.randomSuffix;
    const result=page.locator("#auction-results");
    const flag=result.locator('[data-conditional-roll="'+roll+'"]');
    await flag.waitFor({timeout:30000});
    assert((await flag.innerText()).includes(lang==="ru"?"Шанс неизвестен":"Chance unknown"));
    assert.equal(await result.locator("[data-drop-rate],[data-drop-times]").count(),0);
    const icon=result.getByRole("img",{name:change.name,exact:true});
    await icon.locator("img").evaluate(async img=>{await img.decode();if(!img.naturalWidth)throw Error("Icon not loaded");});
    await icon.hover();
    await page.getByText(change.name,{exact:true}).filter({visible:true}).first().waitFor({timeout:6000});
    await result.screenshot({path:join(output,"forever-roll-tip-"+lang+"-"+width+".png")});
    await page.mouse.move(1,1);
    await page.keyboard.press("Escape");
    await page.getByText(change.name,{exact:true}).filter({visible:true}).first().waitFor({state:"hidden",timeout:6000});
    const log=result.locator("[data-route-journal]");
    await log.locator("summary").click();
    assert((await log.innerText()).includes(change.name));
    const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
    assert.equal(overflow,0);
    assert.deepEqual(errors,[]);
    await result.screenshot({path:join(output,"forever-roll-"+lang+"-"+width+".png")});
    rows.push({lang,width,roll,overflow,errors,icon:true,tooltip:true,journal:true,conditional:true,noRate:true});
    console.log(lang,width,roll,change.name);
    await page.close();
  }
  writeFileSync(join(output,"forever-roll-ui.json"),JSON.stringify(rows,null,2)+"\n");
} finally {await browser.close();}
