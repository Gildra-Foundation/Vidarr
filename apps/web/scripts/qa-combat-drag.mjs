import {offlinePicker} from "./retail-combat-offline.mjs";
import {chromium} from "playwright-core";
import assert from "node:assert/strict";

const origin="http://127.0.0.1:3281";
const offline=offlinePicker(process.env.QA_ESBUILD,`
  import {useState} from "react";
  import {CombatEditor} from "@/components/wow/shared/combat/CombatEditor";
  function Fixture({ru}){
    const [setup,change]=useState({});
    return <CombatEditor edition="forever" character="demo" signedIn={false} ru={ru}
      {...setup} onChange={change}/>;
  }
  export default async function Page({searchParams}){
    return <Fixture ru={(await searchParams).lang==="ru"}/>;
  }
`);
let browser;
try{
  browser=await chromium.launch();
  for(const mobile of [true,false]){
    const page=await browser.newPage({viewport:{width:mobile?390:1440,height:940},
      hasTouch:mobile,reducedMotion:mobile?"reduce":"no-preference"});
    page.setDefaultTimeout(10000);
    const errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    await offline.serve(page,origin);
    await page.goto(origin+"?lang="+(mobile?"ru":"en"));
    await page.locator("summary").first().click();
    await page.getByRole("button",{name:mobile?"Приоритеты":"Priorities",exact:true}).click();
    const rows=page.locator("li[data-ability]");
    const order=()=>rows.evaluateAll(nodes=>nodes.map(el=>el.dataset.ability));
    await rows.first().waitFor();
    await page.evaluate(()=>document.fonts.ready);
    await page.locator("img").evaluateAll(nodes=>Promise.all(nodes.map(n=>n.decode())));
    await rows.first().evaluate(el=>el.scrollIntoView({block:"start",behavior:"instant"}));
    const original=await order();
    const handle=rows.first().getByRole("button",{name:/^Переместить |^Drag /});
    const {x,y,width,height}=await handle.boundingBox();
    const points=[{x:x+width/2,y:y+height/2}];
    for(const i of [1,2,3]){
      const rect=await rows.nth(i).boundingBox();
      points.push({x:x+width/2,y:rect.y+rect.height/2});
    }
    const session=await page.context().newCDPSession(page);
    const touch=(type,point)=>session.send("Input.dispatchTouchEvent",{type,touchPoints:point?[point]:[]});
    const frame=()=>page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
    if(mobile)await touch("touchStart",points[0]);
    else{
      await page.mouse.move(points[0].x,points[0].y);
      await page.mouse.down();
    }
    for(const pt of points.slice(1)){
      if(mobile)await touch("touchMove",pt);
      else await page.mouse.move(pt.x,pt.y);
      await frame();
    }
    if(mobile)await touch("touchEnd");
    else await page.mouse.up();
    await frame();
    assert.deepEqual(await order(),[...original.slice(1,4),original[0],...original.slice(4)]);
    assert.equal(await page.locator('[data-dragging="true"]').count(),0);
    const moved=rows.nth(3).getByRole("button",{name:/^Переместить |^Drag /});
    await moved.focus();
    await page.keyboard.press("ArrowUp");
    await frame();
    assert.equal((await order())[2],original[0]);
    assert.ok(await rows.nth(2).evaluate(el=>el.contains(document.activeElement)));
    assert.match(await page.getByRole("status").innerText(),/Приоритет 3 из 8|Priority 3 of 8/);
    await page.keyboard.press("ArrowDown");
    await frame();
    assert.equal((await order())[3],original[0]);
    assert.ok(await rows.nth(3).evaluate(el=>el.contains(document.activeElement)));
    if(mobile){
      const start=await moved.boundingBox();
      const finger={x:start.x+start.width/2,y:start.y+start.height/2};
      const before=await page.evaluate(()=>scrollY);
      await touch("touchStart",finger);
      await touch("touchMove",{...finger,y:918});
      await page.waitForFunction(y=>scrollY>y+64,before);
      await page.waitForFunction(ability=>document.querySelector("li[data-ability]:last-child")?.dataset.ability===ability,original[0]);
      await touch("touchCancel");
      await frame();
      assert.equal(await page.locator('[data-dragging="true"]').count(),0);
      const after=await page.evaluate(()=>scrollY);
      await frame();
      assert.equal(await page.evaluate(()=>scrollY),after);
    }
    const last=rows.last();
    const lastId=await last.getAttribute("data-ability");
    const up=last.getByRole("button",{name:/ выше$| up$/});
    if(mobile)await up.tap();
    else await up.click();
    assert.equal((await order()).at(-2),lastId);
    assert.deepEqual(errors,[]);
    console.log(mobile?"touch":"mouse","multi-row drag passed");
    await page.close();
  }
}finally{
  await browser?.close();
  offline.clean();
}
