import {offlinePicker} from "./retail-combat-offline.mjs";
import {chromium} from "playwright-core";
import assert from "node:assert/strict";

const origin="http://127.0.0.1:3281";
const offline=offlinePicker(process.env.QA_ESBUILD,`
  import {PickerForm} from "@/components/wow/forever/ForeverPicker";
  export default async function Page({searchParams}){
    return <PickerForm lang={(await searchParams).lang} dungeon={null}/>;
  }
`);
const id="a".repeat(32);
const policy={version:1,edition:"forever",spec:"warrior-fury",mode:"priority",trinkets:false,consumables:false,
  buffs:[],reactionMs:350,rules:[{ability:"bloodthirst",conditions:[{kind:"rage",op:"gte",value:45}]},
    {ability:"whirlwind",conditions:[]}]};
const preset={scenario:"aoe",fightLengthSeconds:177,targets:4};
let browser;
try{
  browser=await chromium.launch();
  for(const [lang,width] of [["ru",390],["en",1440]]){
    const ru=lang==="ru";
    const page=await browser.newPage({viewport:{width,height:900}});
    page.setDefaultTimeout(10000);
    const errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    await offline.serve(page,origin);
    const job={id,state:"done",source:"market",slots:[13],house:111,budgetCopper:100000,
      mode:"quick",combatPolicy:policy,primary:preset,rotationEncounter:preset};
    let submitted;
    await page.route("**/api/wow/forever/auction**",route=>{
      const req=route.request();
      if(req.method()==="POST"){
        const body=req.postDataJSON();
        if(body.slots)submitted=body;
        return route.fulfill({json:job});
      }
      return route.fulfill({json:req.url().includes("?id=")?job:{
        latest:id,houses:[{id:111,faction:3,name:"House"}],profiles:["warrior-fury","mage-fire"].map(id=>({id,faction:3}))
      }});
    });
    await page.goto(origin+"?lang="+lang);
    const result=page.locator("[data-result-rotation]");
    const copy=result.getByRole("button");
    await copy.waitFor();
    assert.match(await result.innerText(),/Мои приоритеты|My priorities/);
    const scenario=page.locator("#fa-scenario");
    assert.equal(await scenario.inputValue(),"profile");
    await page.locator("#fa-profile").selectOption("mage-fire");
    assert.equal(await copy.count(),0);
    await page.locator("#fa-profile").selectOption("warrior-fury");
    await copy.click();
    assert.equal(await scenario.inputValue(),"aoe");
    assert.equal(await page.locator("#fa-seconds").inputValue(),"177");
    assert.equal(await page.locator("#fa-targets").inputValue(),"4");
    const editor=page.locator("summary").filter({hasText:/Ротация · Мои приоритеты|Rotation · My priorities/});
    await editor.click();
    const rules=page.locator("[data-ability]");
    await rules.first().waitFor();
    assert.deepEqual(await rules.evaluateAll(nodes=>nodes.map(el=>el.dataset.ability)),["bloodthirst","whirlwind"]);
    assert.match(await rules.first().innerText(),/≥ 45/);
    const received=page.waitForResponse(r=>r.request().method()==="POST"&&!!r.request().postDataJSON().slots);
    await page.getByRole("button",{name:ru?"Подобрать экипировку":"Find gear",exact:true}).click();
    await received;
    assert.deepEqual(submitted?.combatPolicy,policy);
    assert.deepEqual(submitted?.encounter,preset);
    job.primary=null;
    job.rotationEncounter={scenario:"profile",fightLengthSeconds:640,targets:9};
    await page.reload();
    await copy.waitFor();
    await scenario.selectOption("execute");
    await copy.click();
    assert.equal(await scenario.inputValue(),"profile");
    assert.match(await result.innerText(),/640.*9/);
    assert.ok(await result.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    job.combatPolicy={...policy,version:2};
    await page.reload();
    await result.waitFor();
    assert.equal(await copy.count(),0);
    assert.match(await result.innerText(),/Unsupported configuration|Настройки не поддерживаются/);
    job.combatPolicy=null;
    await page.reload();
    await result.waitFor();
    assert.equal(await copy.count(),0);
    assert.match(await result.innerText(),/Стандартная|Default/);
    assert.deepEqual(errors,[]);
    console.log(lang,width,"recovered policy, incompatible spec, imported and default encounters OK");
    await page.close();
  }
}finally{
  await browser?.close();
  offline.clean();
}
