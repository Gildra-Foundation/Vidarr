import {offlinePicker} from "./retail-combat-offline.mjs";
import {chromium} from "playwright-core";
import assert from "node:assert/strict";

const origin="http://127.0.0.1:3281";
const offline=offlinePicker(process.env.QA_ESBUILD,`
  import {useState} from "react";
  import {CombatEditor} from "@/components/wow/shared/combat/CombatEditor";
  function Fixture({ru}){
    const [setup,change]=useState({combatPolicy:{version:1,edition:"forever",spec:"warrior-fury",
      mode:"priority",trinkets:true,consumables:false,buffs:[],rules:[
        {ability:"bloodthirst",conditions:[
          {kind:"buff",aura:"flurry",active:true},{kind:"stacks",op:"gte",value:1},
          {kind:"rage",op:"gte",value:60},{kind:"rage",op:"lte",value:30}
        ]}
      ]}});
    return <CombatEditor edition="forever" character="fixture" signedIn ru={ru}
      talents="30303213002-050530045122100201" {...setup} onChange={change}/>;
  }
  export default async function Page({searchParams}){
    return <Fixture ru={(await searchParams).lang==="ru"}/>;
  }
`);
let browser;
try{
  browser=await chromium.launch();
  for(const [lang,width] of [["ru",390],["en",1440]]){
    const ru=lang==="ru";
    const page=await browser.newPage({viewport:{width,height:900}});
    page.setDefaultTimeout(15000);
    const errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    await offline.serve(page,origin);
    await page.route("**/api/wow/gear-profiles",route=>route.fulfill({json:{profiles:[],revision:""}}));
    await page.goto(origin+"?lang="+lang);
    await page.locator("summary").first().click();
    await page.getByRole("textbox",{name:ru?"Название профиля":"Profile name"}).fill("Fury");
    const save=page.getByRole("button",{name:ru?"Сохранить":"Save",exact:true});
    assert.ok(await save.isDisabled());
    const rule=page.locator('[data-ability="bloodthirst"]');
    const warning=rule.locator("[data-rule-conflict]");
    await warning.waitFor();
    await rule.locator("summary").click();
    const stale=rule.locator("option:checked:disabled");
    assert.deepEqual(await stale.evaluateAll(nodes=>nodes.map(el=>el.value)),["flurry","stacks"]);
    assert.ok((await stale.allTextContents()).every(x=>x.includes(ru?"нет таланта":"talent unavailable")));
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    const aura=rule.getByRole("combobox",{name:ru?"Эффект":"Buff",exact:true});
    assert.ok(await aura.isVisible());
    assert.ok(await aura.isEnabled());
    assert.ok(await aura.locator('option[value="death-wish"]').isEnabled());
    await aura.selectOption("death-wish");
    await rule.getByRole("combobox",{name:ru?"Условие":"Condition",exact:true}).nth(1).selectOption("seconds");
    assert.equal(await stale.count(),0);
    assert.ok(await save.isEnabled());
    await rule.getByRole("spinbutton").last().fill("60");
    await warning.waitFor({state:"detached"});
    assert.deepEqual(errors,[]);
    console.log(lang,width,"stale aura, stacks, talent repair and inclusive rage bounds OK");
    await page.close();
  }
}finally{
  await browser?.close();
  offline.clean();
}
