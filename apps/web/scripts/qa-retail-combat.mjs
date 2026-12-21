// Run in a disposable local Next dev checkout. The fixture route exists only during this test.
import {offlinePicker} from "./retail-combat-offline.mjs";
import {chromium} from "playwright-core";
import {setTimeout as delay} from "node:timers/promises";
import {copyFileSync,mkdirSync,rmdirSync,unlinkSync} from "node:fs";
import assert from "node:assert/strict";
const base=new URL(process.env.GILDRA_TEST_WEB??"http://127.0.0.1:3281");
assert.ok(["localhost","127.0.0.1"].includes(base.hostname));
const fixture="rotation-fixture-"+process.pid;
const route=new URL("../app/(site)/dev/"+fixture+"/",import.meta.url);
const file=new URL("page.tsx",route);
const offline=process.env.QA_ESBUILD?offlinePicker(process.env.QA_ESBUILD):null;
if(!offline)mkdirSync(route);
const browser=await chromium.launch();
try{
  if(!offline)copyFileSync(new URL("./retail-combat-fixture.tsx.txt",import.meta.url),file);
  for(const picker of ["farm","auction"])for(const ru of [false,true])for(const width of [390,1440]){
    const page=await browser.newPage({viewport:{width,height:900},hasTouch:width===390});
    if(offline)await offline.serve(page,base.origin);
    const errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    page.on("console",m=>{if(m.text().includes("same key"))errors.push(m.text());});
    await page.addInitScript(()=>localStorage.setItem("gildra-consent","declined"));
    await page.route("**/api/wow/**",route=>route.request().url().endsWith("/gear-profiles")
      ?route.fulfill({json:{revision:"",profiles:[{id:"old",name:"Old build",combatPolicy:{version:1,edition:"retail",spec:"devourer-demon-hunter",mode:"set",rules:[{ability:"void-ray",conditions:[]}],trinkets:false,consumables:false,buffs:[]}}]}})
      :route.fulfill({status:404,json:{error:"not_found"}}));
    const url=new URL("/dev/"+fixture+"?picker="+picker+"&lang="+(ru?"ru":"en"),base);
    // Next can briefly return 404 while its file watcher registers the test route.
    for(let attempt=0; ; ++attempt){
      const response=await page.goto(url.href,{timeout:90000});
      if(response?.status()===404 && attempt<4){await delay(750);continue;}
      assert.equal(response?.status(),200);
      break;
    }
    const editor=page.locator("details").filter({has:page.locator(">summary",{hasText:ru?/^Ротация ·/:/^Rotation ·/})}).first();
    await editor.locator("summary").first().click();
    await editor.getByRole("button",{name:ru?"Приоритеты":"Priorities",exact:true}).click();
    await editor.getByRole("textbox",{name:ru?"Название профиля":"Profile name"}).waitFor();
    const images=editor.locator("img");
    await images.last().scrollIntoViewIfNeeded();
    await images.evaluateAll(nodes=>Promise.all(nodes.map(el=>el.decode())));
    assert.equal(await images.count(),14);
    assert.ok(await editor.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    for (const tree of ["one","none","fire","void"]) {
      await page.goto(new URL("/dev/"+fixture+"?picker="+picker+"&lang="+(ru?"ru":"en")+"&tree="+tree,base).href);
      await editor.locator("summary").first().click();
      const priority=editor.getByRole("button",{name:ru?"Приоритеты":"Priorities",exact:true});
      if (tree==="void") {
        await editor.getByRole("combobox",{name:ru?"Профиль":"Profile",exact:true}).selectOption({label:"Old build"});
        const repair=editor.getByRole("button",{name:ru?"Добавить Поглощение":"Add Consume",exact:true});
        await repair.waitFor();
        const save=editor.getByRole("button",{name:ru?"Сохранить":"Save",exact:true});
        assert.ok(await save.isDisabled());
        assert.ok(await editor.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
        await repair.click();
        await repair.waitFor({state:"detached"});
        assert.ok(await save.isEnabled());
        await priority.click();
        assert.deepEqual(await editor.locator("li[data-ability]").evaluateAll(rows=>rows.map(r=>r.dataset.ability)),["void-ray","consume"]);
      } else if (tree==="none") {
        await editor.getByText(ru?/Для этих талантов/:/No supported abilities/).waitFor();
        assert.ok(await priority.isDisabled());
        assert.ok(await editor.getByRole("button",{name:ru?"Стандартная":"Default",exact:true}).isEnabled());
      } else {
        await priority.click();
        await editor.locator("li[data-ability]").first().waitFor();
        const keys=await editor.locator("li[data-ability]").evaluateAll(rows=>rows.map(r=>r.dataset.ability));
        assert.deepEqual(keys,tree==="one"?["kill-command"]:["fire-blast","fireball"]);
      }
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    }
    assert.deepEqual(errors,[]);
    console.log("PASS",picker,ru?"ru":"en",width);
    await page.close();
  }
}finally{
  await browser.close();
  if(offline)offline.clean();
  else {unlinkSync(file);rmdirSync(route);}
}
