// Run in a disposable local Next dev checkout. The fixture route exists only during this test.
import {chromium} from "playwright-core";
import {copyFileSync,mkdirSync,rmdirSync,unlinkSync} from "node:fs";
import assert from "node:assert/strict";
const base=new URL(process.env.GILDRA_TEST_WEB??"http://127.0.0.1:3281");
assert.ok(["localhost","127.0.0.1"].includes(base.hostname));
const route=new URL("../app/(site)/dev/rotation-fixture/",import.meta.url);
const file=new URL("page.tsx",route);
mkdirSync(route);
const browser=await chromium.launch();
try{
  copyFileSync(new URL("./retail-combat-fixture.tsx.txt",import.meta.url),file);
  for(const picker of ["farm","auction"])for(const ru of [false,true])for(const width of [390,1440]){
    const page=await browser.newPage({viewport:{width,height:900},hasTouch:width===390});
    const errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    page.on("console",m=>{if(m.text().includes("same key"))errors.push(m.text());});
    await page.addInitScript(()=>localStorage.setItem("gildra-consent","declined"));
    await page.route("**/api/wow/**",route=>route.request().url().endsWith("/gear-profiles")
      ?route.fulfill({json:{revision:"",profiles:[]}})
      :route.fulfill({status:404,json:{error:"not_found"}}));
    await page.goto(new URL("/dev/rotation-fixture?picker="+picker+"&lang="+(ru?"ru":"en"),base).href);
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
    assert.deepEqual(errors,[]);
    console.log("PASS",picker,ru?"ru":"en",width);
    await page.close();
  }
}finally{
  await browser.close();
  unlinkSync(file);
  rmdirSync(route);
}
