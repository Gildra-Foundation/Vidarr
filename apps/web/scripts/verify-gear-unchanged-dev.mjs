// Exercise the unmodified public mage control against the DEV-only guest API.
import {chromium} from "playwright";
import assert from "node:assert/strict";
import {mkdirSync,writeFileSync} from "node:fs";
const output=process.argv[2];
assert(output,"Specify an output directory");
mkdirSync(output,{recursive:true});
const browser=await chromium.launch();
const rows=[];
try{
  for(const lang of ["ru","en"])for(const width of [390,1440]){
    const context=await browser.newContext({locale:lang,viewport:{width,height:width===390?844:960},reducedMotion:"reduce"});
    const page=await context.newPage();
    const errors=[];page.on("pageerror",e=>errors.push(e.message.slice(0,100)));
    const host="https://dev.wowarcana.com",url=host+"/api/wow/forever/auction";
    const out=output+"/forever-"+lang+"-"+width;
    await page.goto(host+(lang==="ru"?"/ru":"")+"/wow/forever/auction",{waitUntil:"domcontentloaded"});
    await page.locator('#fa-profile option[value="mage-fire"]').waitFor({state:"attached",timeout:60000});
    const decline=page.getByRole("button",{name:lang==="ru"?"Отклонить":"Decline"});await decline.click({timeout:15000});
    await page.locator("#fa-profile").selectOption("mage-fire");
    const go=page.locator('#auction-search button[type=submit]');
    assert(await go.isDisabled());
    await page.locator('#fa-source').selectOption("combined");
    await page.locator('#fa-source').selectOption("loot");
    const slots=page.locator('[id^=fa-slot-]');
    assert.equal(await slots.count(),17);
    const toggle=page.getByRole('button',{name:lang==="ru"?"Выбрать все слоты":"Select all slots"});
    await toggle.click();
    await page.getByRole("button",{name:lang==="ru"?"Снять все слоты":"Clear all slots"}).click();
    await page.locator("#fa-location-scholomance").click();
    assert(await go.isDisabled());
    await page.locator("#fa-slot-1").click();
    assert(await go.isEnabled());
    const overflow=()=>page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
    assert.equal(await overflow(),0);
    await page.locator("#auction-search").screenshot({path:out+"-form.png"});
    const post=page.waitForResponse(r=>r.url()===url&&r.request().method()==="POST");
    await go.click();
    const res=await post,request=res.request().postDataJSON();assert.equal(res.status(),202);assert.deepEqual(request.slots,[1]);assert.deepEqual(request.locations,["scholomance"]);
    let {id}=await res.json();
    let resumed=false;
    if(width===390&&lang==="ru"){
     // Queued jobs have no pinned snapshot. Wait for this job's own
     // checkpoint before stopping it, even when a long search is ahead.
     const deadline=Date.now()+600000;
     let checkpoint=false;
     while(Date.now()<deadline){
       const response=await context.request.get(url+"?id="+id);
       assert(response.ok());
       const j=await response.json();
       assert(["queued","running"].includes(j.state),"Search ended before the cancellation check");
       if(j.state==="running"&&j.stage&&j.stage!=="market"&&j.expiresAt){
         checkpoint=true;
         break;
       }
       await page.waitForTimeout(j.state==="queued"?1000:150);
     }
     assert(checkpoint,"No resumable checkpoint before the deadline");
     const stop=page.waitForResponse(r=>r.request().method()==="DELETE");
     await page.getByRole("button",{name:"Остановить"}).click();
     const cancel=await (await stop).json();assert.equal(cancel.state,"cancelled");
     assert(cancel.canResume,"Cancellation must retain a resumable search");
     const restart=page.waitForResponse(r=>r.url()===url&&r.request().method()==="POST");
     await page.getByRole("button",{name:"Продолжить подбор"}).click({timeout:30000});
     const continuation=await restart;
     assert.equal(continuation.status(),202);
     assert.deepEqual(continuation.request().postDataJSON(),{resume:id});
     const next=(await continuation.json()).id;
     assert(next&&next!==id);
     id=next;
     resumed=true;
    }
    await page.waitForFunction(()=>document.querySelector("#auction-results [role=status]")?.textContent?.match(/completed|complete|checked|завершён|сочетания/i),undefined,{timeout:600000});
    await page.getByText(lang==="ru"?"В проверенных сборках прирост DPS не подтверждён.":"No confirmed DPS gain in the tested loadouts.",{exact:true}).waitFor();
    const job=await (await context.request.get(url+"?id="+id)).json();
    assert.equal(job.state,"done");
    assert.equal(job.bestDps.gain,0);
    assert.equal(job.bestDps.changes.length,0);
    assert(job.domainExhausted);
    assert.equal(await page.locator("#auction-results [data-native-check]").count(),0);
    assert(!job.native&&!job.nativeValue);
    console.log("PASS",lang,width);
    await page.locator("#auction-results").screenshot({path:out+"-result.png"});
    assert.equal(await overflow(),0);assert.deepEqual(errors,[]);
    rows.push({lang,width,revision:job.revision,source:request.source,slots:request.slots,state:job.state,resumed,gain:job.bestDps.gain,changes:job.bestDps.changes.length,exhaustive:job.domainExhausted,errors,overflow:await overflow()});
    writeFileSync(output+"/forever-ui.json",JSON.stringify(rows,null,2));
    await context.close();
  }
}finally{await browser.close()}
