import {offlinePicker} from "./retail-combat-offline.mjs";
import {chromium} from "playwright-core";
import assert from "node:assert/strict";

const id="a".repeat(32);
const origin="http://127.0.0.1:3281";
const offline=offlinePicker(process.env.QA_ESBUILD,`
  import {useState} from "react";
  import {CombatComparison} from "@/components/wow/shared/combat/CombatComparison";
  import {rotationReplay} from "@/components/wow/forever/ForeverPicker";
  export default async function Page({searchParams}){
    const {lang,same,retail}=await searchParams;
    const set=(key,dps,cost)=>({changes:[{key,slot:"trinket",description:key}],dps,cost,gainSE:1});
    if(retail){
      const Replay=()=>{
        const [other,select]=useState(false);
        return <><button id="switch" onClick={()=>select(true)}>Switch</button>
          <CombatComparison ru={lang==="ru"} edition="retail" slotName={s=>s} result={{
            policy:{version:1,edition:"retail",spec:"fury-warrior",mode:"priority",trinkets:true,
              consumables:false,buffs:[],rules:[{ability:"bloodthirst",conditions:[]}],queueLagMs:other?300:50,invulnerableSeconds:other?6:undefined},
            jobId:(other?"b":"a").repeat(32),scope:"Fury",
            encounter:{scenario:"single-target",fightLengthSeconds:60,targets:1},
            baseline:230,...set(other?"B":"A",other?267:259,10000)
          }}/>
        </>;
      };
      return <Replay/>;
    }
    return <CombatComparison ru={lang==="ru"} edition="forever" slotName={s=>s} result={{
      jobId:"${id}",replay:rotationReplay({demo:"warrior-fury"}),scope:"Fury",
      encounter:{scenario:"single-target",fightLengthSeconds:60,targets:1},
      baseline:230,...set("23041",273,100000),valueSet:same?set("23041",273,100000):set("19406",259,10000)
    }}/>;
  }
`);
let browser;
try{
  browser=await chromium.launch();
  for(const [lang,width] of [["ru",390],["en",1440]]){
    const page=await browser.newPage({viewport:{width,height:900},hasTouch:width===390});
    page.setDefaultTimeout(6000);
    const errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    await offline.serve(page,origin);
    const requests=[];
    await page.route("**/api/wow/forever/auction",route=>{
      requests.push(route.request().postDataJSON());
      const row={dps:[259,273],delta:14,se:0.53};
      return route.fulfill({json:{state:"done",iterations:750,rows:[row,row]}});
    });
    const panel=page.locator("[data-combat-comparison]");
    await page.goto(origin+"?lang="+lang);
    await panel.locator("summary").click();
    await panel.getByRole("button",{name:/Прирост за золото|Gain per gold/}).click();
    await panel.getByRole("button",{name:/Максимум DPS|Maximum DPS/}).click();
    const rows=panel.locator("section");
    assert.equal(await panel.locator("[data-combat-different]").count(),0);
    assert.match(await rows.first().innerText(),/19406/);
    assert.match(await rows.first().innerText(),/29 DPS/);
    assert.match(await rows.last().innerText(),/23041/);
    await panel.getByRole("button",{name:/Проверить оба комплекта|Test both sets/}).click();
    await panel.locator("[data-cross-result]").getByText(/750/).waitFor();
    assert.equal(await panel.locator("[data-cross-result] > div").count(),1);
    assert.match(await panel.locator("[data-replay-margin]").innerText(),/1[.,]04 DPS/);
    assert.equal(await panel.locator("[data-replay-uncertain]").count(),0);
    assert.deepEqual(requests,[{demo:"warrior-fury",compareRotations:[{id,goal:"bestValue"},id]}]);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.goto(origin+"?lang="+lang+"&same=1");
    await panel.locator("summary").click();
    assert.equal(await panel.getByRole("button").count(),1);
    let missing=false;
    await page.route("**/api/wow/gear-replay",route=>route.fulfill({json:{iterations:750,rows:missing?[
      {dps:[259,267],delta:8},{dps:[270,260],delta:-10}
    ]:[
      {dps:[259,267],delta:8,errors:[3,2]},
      {dps:[270,260],delta:-10,errors:[2,3]}
    ]}}));
    await page.goto(origin+"?lang="+lang+"&retail=1");
    await panel.locator("summary").click();
    const pin=panel.getByRole("button",{name:/Закрепить результат|Pin result/});
    await pin.click();
    await page.locator("#switch").click();
    await pin.click();
    assert.match(await rows.first().innerText(),lang==="ru"?/50 мс/:/50 ms/);
    assert.match(await rows.last().innerText(),lang==="ru"?/300 мс/:/300 ms/);
    assert.match(await rows.last().innerText(),/10–16 [сs]/);
    assert.equal(await panel.locator("[data-combat-different]").count(),1);
    await panel.getByRole("button",{name:/Проверить оба комплекта|Test both sets/}).click();
    const bounds=panel.locator("[data-replay-margin]");
    await bounds.last().waitFor();
    assert.equal(await bounds.count(),2);
    assert.match(await bounds.first().innerText(),/9[.,]8 DPS/);
    assert.match(await bounds.first().innerText(),lang==="ru"?/в пределах погрешности/:/within the margin/);
    assert.equal(await bounds.last().locator("[data-replay-uncertain]").count(),0);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    missing=true;
    await panel.getByRole("button",{name:/Проверить оба комплекта|Test both sets/}).click();
    await panel.locator("[data-replay-unknown]").first().waitFor();
    assert.equal(await bounds.count(),0);
    assert.deepEqual(errors,[]);
    await page.close();
    console.log(lang,width,"value + DPS, receipt order, duplicate suppression, paired and conservative bounds OK");
  }
}finally{
  await browser?.close();
  offline.clean();
}
