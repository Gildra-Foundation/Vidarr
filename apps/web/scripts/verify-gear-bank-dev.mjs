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
player.equipment.items[11]={};
player.name="Control Test";
const bags=JSON.parse(readFileSync(join(output,"forever-bank-format.json"),"utf8")).export;
const upload={name:"mage.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify(profile))};
const browser=await chromium.launch();
const rows=[];
try {
  const context=await browser.newContext({reducedMotion:"reduce"});
  let job,foreign;
  const rejected={};
  for(const lang of ["ru","en"])for(const width of [390,1440]){
    const page=await context.newPage(),errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    await page.setViewportSize({width,height:width===390?844:960});
    await page.goto(host+(lang==="ru"?"/ru":"")+"/wow/forever/auction",{waitUntil:"domcontentloaded"});
    await page.locator('#fa-profile option[value="mage-fire"]').waitFor({state:"attached",timeout:60000});
    if(!job){
      await page.getByRole("button",{name:"Отклонить"}).click({timeout:15000});
      await page.locator("#fa-profile").selectOption("");
      await page.locator("#fa-file").setInputFiles(upload);
      await page.locator("#fa-source").selectOption("loot");
      await page.locator("#fa-location-uldaman").click();
      await page.locator("#fa-slot-10").click();
      await page.locator("#fa-slot-11").click();
      await page.locator("#fa-mode").selectOption("full");
      const area=page.locator("#fa-inventory"),confirm=page.locator("#fa-confirm-bags");
      const submit=page.locator("#auction-search button[type=submit]");
      await area.locator("..").locator("summary").click();
      const href=await page.locator("a[download][href*='WowArcanaForever']").getAttribute("href");
      assert.equal(href,"/downloads/WowArcanaForever-1.0.0.zip");
      const download=await context.request.get(host+href,{maxRedirects:0});
      assert.equal(download.status(),200);
      assert((await download.body()).equals(readFileSync(new URL("../public"+href,import.meta.url))));
      await area.fill(JSON.stringify({...bags,edition:"retail"}));
      assert.equal(await confirm.count(),0);
      assert(await submit.isDisabled());
      await area.fill(JSON.stringify(bags));
      await confirm.waitFor();
      const preview=await page.locator("[data-bank-preview]").innerText();
      assert(preview.includes("Control Test · ControlRealm")&&preview.includes("Сумки · 2 / Банк · 2"));
      assert.equal(await confirm.isChecked(),false);
      assert(await submit.isDisabled());
      await confirm.click();
      assert(await submit.isEnabled());
      await area.fill(JSON.stringify(bags)+" ");
      assert(await submit.isDisabled());
      assert.equal(await confirm.isChecked(),false);
      await confirm.click();
      await page.locator("#fa-file").setInputFiles({...upload,name:"again.json"});
      assert.equal(await area.inputValue(),"");
      assert.equal(await confirm.count(),0);
      await area.fill(JSON.stringify(bags));
      assert(await submit.isDisabled());
      await confirm.click();

      const custom={source:"loot",mode:"full",slots:[10,11],locations:["uldaman"],profile};
      const input={...bags,confirmed:true};
      const cases={name:{name:"Other"},confirmed:{confirmed:false},edition:{edition:"retail"},
        duplicate:{bank:[bags.bank[0],bags.bank[0]]},account:{bank:[{...bags.bank[0],bag:15}]},
        missing:{equipped:bags.equipped.slice(1)},enchant:{equipped:bags.equipped.map((x,i)=>i===0?{...x,enchant:123456}:x)}};
      for(const [key,diff] of Object.entries(cases)){
        const response=await context.request.post(endpoint,{headers:{Origin:host},data:{...custom,inventory:{...input,...diff}}});
        assert.equal(response.status(),400);
        rejected[key]=response.status();
      }
      assert(!(await (await context.request.get(endpoint)).json()).latest);
      const post=page.waitForResponse(r=>r.url()===endpoint&&r.request().method()==="POST");
      await submit.click();
      const res=await post,request=res.request().postDataJSON();
      assert.equal(res.status(),202);
      assert.deepEqual(request.inventory,input);
      assert.deepEqual(request.slots,[10,11]);
      const {id}=await res.json();
      const other=await browser.newContext();
      await other.request.get(endpoint);
      foreign=(await other.request.get(endpoint+"?id="+id)).status();
      assert.equal(foreign,404);
      await other.close();
      const end=Date.now()+600000;
      do{
        await page.waitForTimeout(2000);
        const reply=await context.request.get(endpoint+"?id="+id);
        assert(reply.ok());
        job=await reply.json();
      }while(["queued","running"].includes(job.state)&&Date.now()<end);
      assert.equal(job.state,"done");
      assert(job.bankImport&&!job.manualBags&&job.inventoryCount===4&&job.inventorySkipped===0);
      assert(job.domainExhausted&&job.mode==="full"&&!job.randomProperties);
      const w=job.bestDps;
      assert(w.gain>1.96*w.gainStandardError&&w.copper===0&&!w.purchases.length&&!w.lots.length);
      assert.equal(w.changes.length,2);
      assert(w.changes.every(c=>c.acquisition==="owned"&&!c.sources?.length));
      assert(!JSON.stringify(job).includes("ControlRealm"));
      console.log("DEV",w.changes.map(c=>c.item),job.scored,job.simulationFights);
    }
    const result=page.locator("#auction-results");
    const finished=lang==="ru"?"Проверены все допустимые сочетания.":"All eligible combinations checked.";
    await result.locator("[role=status]").filter({hasText:finished}).waitFor({timeout:30000});
    await result.locator("[data-bank-import]").waitFor({timeout:30000});
    assert.equal(await result.locator("article [role=img]").count(),2);
    assert.equal(await result.locator("[data-bank-import]").innerText(),lang==="ru"
      ?"Сумки и личный банк · игровой мир подтверждён вручную":"Bags and personal bank · realm confirmed manually");
    assert.equal(await result.locator("[data-manual-bags],[data-drop-rate],[data-drop-times]").count(),0);
    await page.evaluate(()=>document.fonts.ready);
    const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
    assert.equal(overflow,0);
    await result.screenshot({path:join(output,"forever-bank-"+lang+"-"+width+".png"),animations:"disabled"});
    assert.deepEqual(errors,[]);
    rows.push({lang,width,overflow,errors,finished:true});
    console.log("PASS",lang,width);
    await page.close();
  }
  const fields=["engineRevision","revision","baselineDps","bestDps","slots","locations","mode","domainExhausted",
    "visited","domainSize","scored","simulationFights","inventoryCount","inventorySkipped","manualBags","bankImport"];
  writeFileSync(join(output,"forever-bank-dev.json"),JSON.stringify({rows,rejected,foreign,
    ...Object.fromEntries(fields.map(k=>[k,job[k]]))},null,2)+"\n");
}finally{await browser.close()}
