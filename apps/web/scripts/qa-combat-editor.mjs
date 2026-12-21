// Run against a private local DEV stack. Set GILDRA_TEST_MARKET=1 to submit two real demo jobs.
import {chromium} from "playwright-core";
import assert from "node:assert/strict";
import {foreverControls} from "../lib/wow/gear/foreverControls.ts";
const base=new URL(process.env.GILDRA_TEST_WEB??"http://127.0.0.1:3281");
assert.ok(["localhost","127.0.0.1"].includes(base.hostname));
const browser=await chromium.launch();
try {
  for(const width of [1440,390])for(const ru of [false,true]){
    const page=await browser.newPage({viewport:{width,height:930},hasTouch:width===390,reducedMotion:"reduce"});
    const errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    await page.addInitScript(()=>localStorage.setItem("gildra-consent","declined"));
    await page.goto(new URL((ru?"/ru":"")+"/wow/forever/auction",base).href);
    const select=page.locator("#fa-profile");
    const editor=page.locator("details").filter({has:page.locator(">summary",{hasText:ru?"Ротация":"Rotation"})}).first();
    for(const spec of [...Object.keys(foreverControls),"warrior-fury"]){
      await select.selectOption(spec);
      await editor.locator("summary").first().click();
      await editor.getByRole("button",{name:ru?"Приоритеты":"Priorities",exact:true}).click();
      await page.evaluate(()=>document.fonts.ready);
      const images=editor.locator("img");
      await images.last().scrollIntoViewIfNeeded();
      await images.evaluateAll(nodes=>Promise.all(nodes.map(el=>el.decode())));
      assert.equal(await images.count(),2*(spec==="warrior-fury"?8:Object.keys(foreverControls[spec].actions).length));
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),spec);
    }
    const first=editor.locator("li").first();
    if(width===1440){
      const handle=editor.getByRole("button",{name:ru?"Переместить Кровавая ярость":"Drag Bloodrage"});
      await handle.scrollIntoViewIfNeeded();
      const a=await handle.boundingBox(),b=await first.boundingBox();
      await page.mouse.move(a.x+10,a.y+10);
      await page.mouse.down();
      await page.mouse.move(b.x+15,b.y+12,{steps:10});
      await page.mouse.up();
    }else{
      await editor.getByRole("button",{name:ru?"Кровавая ярость выше":"Bloodrage up"}).tap();
    }
    assert.equal(await first.getAttribute("data-ability"),"bloodrage");
    await first.locator("summary").click();
    await first.getByRole("button",{name:ru?"Добавить условие":"Add condition"}).click();
    await first.locator("input").fill("45");
    if(process.env.GILDRA_TEST_MARKET==="1"&&!ru&&width===1440){
      await page.locator("#fa-scenario").selectOption("single-target");
      await page.locator("#fa-seconds").fill("30");
      await page.locator("#fa-budget").fill("4");
      if(await page.locator("#fa-slots input:checked").count())await page.locator("#fa-slots button").last().click();
      await page.locator("#fa-slot-1").evaluate(el=>el.click());
      const run=page.getByRole("button",{name:"Find gear",exact:true});
      const comparison=page.locator("[data-combat-comparison]");
      const pin=comparison.getByRole("button",{name:/Pin result/});
      await run.click();
      await comparison.locator("summary").click({timeout:150000});
      await pin.click();
      await editor.getByRole("button",{name:"Default",exact:true}).click();
      await run.click();
      await comparison.getByRole("button",{name:/Pin result/}).waitFor({state:"hidden"});
      await pin.click({timeout:150000});
      assert.match(await comparison.innerText(),/Bloodrage \(Rage ≥ 45\)/);
      assert.match(await comparison.innerText(),/Δ [+-]/);
      await comparison.getByRole("button",{name:"Test both sets with both rotations"}).click();
      const matrix=comparison.locator("[data-cross-result]");
      await matrix.waitFor({timeout:150000});
      assert.match(await matrix.innerText(),/750 fights per set/);
      assert.equal((await matrix.innerText()).match(/DPS SE/g)?.length,2);
      console.log(await comparison.innerText());
    }
    assert.deepEqual(errors,[]);
    console.log("PASS",width,ru?"ru":"en");
    await page.close();
  }
} finally {await browser.close();}
