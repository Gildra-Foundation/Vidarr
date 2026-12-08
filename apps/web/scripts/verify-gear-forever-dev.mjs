// Public demo data only. This exercises the live DEV site and creates two
// short-lived guest results per browser. The destination cannot be overridden.
import {chromium} from "playwright";
import assert from "node:assert/strict";
import {mkdirSync,readFileSync,writeFileSync} from "node:fs";
import {gunzipSync} from "node:zlib";
import {join} from "node:path";

const host="https://dev.wowarcana.com",endpoint=host+"/api/wow/forever/auction";
const output=process.argv[2];
assert(output,"Specify an output directory");
mkdirSync(output,{recursive:true});
const file=new URL("../../../scripts/forever-auction/reference/controls.json.gz",import.meta.url);
const profile=JSON.parse(gunzipSync(readFileSync(file)))["mage-fire"];
const player=profile.raid.parties[0].players[0];
Object.assign(player,{profession1:"Engineering",profession2:"Tailoring"});
player.equipment.items[1]={id:6723}; // Known weaker necklace, keep both sides of the comparison visible.
const browser=await chromium.launch();
const rows=[];

async function verify(lang,width){
  const context=await browser.newContext({locale:lang,viewport:{width,height:width===390?844:960},reducedMotion:"reduce"});
  const page=await context.newPage(),errors=[];
  page.on("pageerror",error=>errors.push(error.message));
  const out=join(output,"forever-"+lang+"-"+width);
  await page.goto(host+(lang==="ru"?"/ru":"")+"/wow/forever/auction",{waitUntil:"domcontentloaded"});
  await page.locator('#fa-profile option[value="mage-fire"]').waitFor({state:"attached",timeout:60000});
  const decline=page.getByRole("button",{name:lang==="ru"?"Отклонить":"Decline"});
  await decline.click({timeout:15000});
  await page.locator("#fa-profile").selectOption("");
  await page.locator("#fa-file").setInputFiles({name:"mage.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify(profile))});
  const submit=page.locator('#auction-search button[type=submit]');
  await page.locator("#fa-source").selectOption("loot");
  assert(await submit.isDisabled());
  assert.equal(await page.locator("[id^=fa-slot-]").count(),17);
  await page.getByRole("button",{name:lang==="ru"?"Выбрать все слоты":"Select all slots"}).click();
  await page.getByRole("button",{name:lang==="ru"?"Снять все слоты":"Clear all slots"}).click();
  await page.locator("#fa-slot-1").click();
  assert(await submit.isDisabled());
  const library=page.locator("[data-forever-library]"),jobs=[];
  for(const place of ["dire-maul","scholomance"]){
    if(jobs.length)await page.locator("#fa-location-dire-maul").click();
    await page.locator("#fa-location-"+place).click();
    const post=page.waitForResponse(r=>r.url()===endpoint&&r.request().method()==="POST");
    await submit.click();
    const res=await post,request=res.request().postDataJSON();
    assert.equal(res.status(),202);
    assert.deepEqual(request.slots,[1]);
    assert.deepEqual(request.locations,[place]);
    const {id}=await res.json();
    // DEV runs a single combat worker. Bound the queue separately so a
    // concurrent control cannot consume this search's simulation deadline.
    const queuedUntil=Date.now()+600000;
    let job,runningUntil;
    do{
      await page.waitForTimeout(1500);
      const response=await context.request.get(endpoint+"?id="+id);
      assert(response.ok());
      job=await response.json();
      assert.equal(job.id,id);
      if(job.state==="running")runningUntil??=Date.now()+320000;
      if(job.state==="queued")assert.equal(runningUntil,undefined);
    }while(["running","queued"].includes(job.state)&&Date.now()<(runningUntil??queuedUntil));
    assert.equal(job.state,"done");
    const winner=job.bestDps;
    assert(winner.gain>1.96*winner.gainStandardError);
    assert.equal(winner.copper,0);
    assert.equal(winner.changes.length,1);
    const [change]=winner.changes;
    assert.equal(change.oldItem.id,6723);
    assert.equal(change.slot,"Neck");
    assert(change.sources.some(s=>s.location===place));
    const pair=page.locator("#auction-results article [role=img] img");
    await page.waitForFunction(()=>[...document.querySelectorAll("#auction-results article [role=img] img")]
      .filter(x=>x.complete&&x.naturalWidth>0).length===2);
    const preset=page.locator("#auction-results [data-native-check=dps]");
    await preset.waitFor();
    assert.equal(await preset.getAttribute("open"),null);
    assert.equal(await page.locator("#auction-results [data-native-check=value]").count(),0);
    assert.equal(job.native.preset,"mage-fire");
    assert.deepEqual(job.native.changes,{neck:change.item.id});
    assert.deepEqual(job.native.emptySlots,[]);
    await page.locator("#auction-results").screenshot({path:out+"-"+place+".png"});
    for(const [index,item] of [[1,change.item],[0,change.oldItem]]){
      const record=job.records[item.id];
      const tooltip=page.locator(".db-wow-tooltip").filter({hasText:record.name[lang]??record.name.en}).first();
      await pair.nth(index).hover();
      await tooltip.waitFor({timeout:8000});
      await page.waitForTimeout(350);
      const bounds=await tooltip.evaluate(node=>{
        const bubble=node.closest(".ui-tooltip")?.getBoundingClientRect();
        const panel=node.getBoundingClientRect();
        return !!bubble&&panel.left>=bubble.left-1&&panel.right<=bubble.right+1&&panel.left>=0&&panel.right<=innerWidth;
      });
      assert(bounds,"Item tooltip exceeds its panel");
      if(index===1)await page.screenshot({path:out+"-"+place+"-tooltip.png"});
      await page.mouse.move(0,0);
      await tooltip.waitFor({state:"hidden"});
    }
    const times=page.locator("#auction-results [data-drop-times]");
    const rate=page.locator("#auction-results [data-drop-rate]");
    let observed=null;
    if(place==="dire-maul"){
      assert.equal(change.item.id,18397);
      assert.deepEqual(job.observedRates,{"dire-maul":{source:"dire-maul",samples:{"11487/18397":[19.9,836,8]}}});
      assert.equal(await rate.innerText(),lang==="ru"?"19,9%":"19.9%");
      assert.equal(await rate.getAttribute("href"),"https://www.neverff.com/wow-forever/dungeons/dire-maul#boss-8");
      await times.locator("summary").focus();
      await page.keyboard.press("Enter");
      const time=times.locator("input"),estimate=times.locator("li b");
      await time.waitFor();
      assert.equal(await estimate.count(),0);
      assert((await times.innerText()).includes("836"));
      for(const invalid of ["0","-1","1.5","1441"]){
        await time.fill(invalid);
        assert.equal(await estimate.count(),0);
      }
      await time.fill("10");
      await estimate.waitFor();
      const displayedMinutes=async()=>Number((await estimate.innerText()).replace(",",".").match(/\d+(?:\.\d+)?/)?.[0]);
      const minutesForTen=await displayedMinutes();
      assert.equal(minutesForTen,50.3);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
      await page.locator("#auction-results").screenshot({path:out+"-estimate.png"});
      await time.fill("20");
      const minutesForTwenty=await displayedMinutes();
      assert.equal(minutesForTwenty,100.5);
      await times.locator("summary").click();
      const [percent,kills]=job.observedRates[place].samples["11487/18397"];
      observed={npc:change.sources[0].npcId,item:change.item.id,kills,percent,minutesForTen,minutesForTwenty};
    }else{
      assert.equal(change.item.id,13960);
      assert.deepEqual(job.observedRates,{});
      assert.equal(await rate.count(),0);
      assert.equal(await times.count(),0);
    }
    if(!jobs.length)await library.locator("summary").click();
    await library.locator("input:not([type=checkbox])").first().fill(place);
    await library.getByRole("button",{name:/^Save$|^Сохранить$/}).click();
    await library.locator("#fa-saved-"+id).waitFor();
    jobs.push(id);
    rows.push({lang,width,place,revision:job.revision,native:job.native,observed,mode:job.mode,state:job.state,winner,baseline:job.baselineDps,engine:job.engineRevision,icons:await pair.count()});
  }
  for(const id of jobs)await library.locator("#fa-saved-"+id).click();
  const comparison=library.locator("[data-gear-comparison]");
  await comparison.waitFor();
  const description=await comparison.innerText();
  const expected=lang==="ru"?["Шея","Забытый город","Некроситет"]:["Neck","Dire Maul","Scholomance"];
  for(const name of expected)assert(description.includes(name),"Missing localized label "+name);
  const delta=rows.at(-1).winner.dps-rows.at(-2).winner.dps;
  assert(description.includes("DPS · Δ "+delta.toLocaleString(lang,{maximumFractionDigits:4})));
  await library.screenshot({path:out+"-compare.png"});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
  await page.reload({waitUntil:"domcontentloaded"});
  await library.locator("summary").click();
  await library.locator("#fa-saved-"+jobs[1]).waitFor();
  const other=await browser.newContext();
  assert.equal((await (await other.request.get(endpoint)).json()).saved.length,0);
  for(const id of jobs)assert.equal((await other.request.get(endpoint+"?id="+id)).status(),404);
  await other.close();
  assert.deepEqual(errors,[]);
  await context.close();
  console.log("PASS",lang,width);
  writeFileSync(join(output,"forever-positive-final.json"),JSON.stringify(rows,null,2));
}
try{
  for(const lang of ["ru","en"])for(const width of [390,1440])await verify(lang,width);
}finally{await browser.close();}
