// Exercise the picker without submitting jobs. No visitor state is persisted.
import assert from "node:assert/strict";
import {chromium} from "playwright";

const origin = process.argv[2] ?? "https://dev.wowarcana.com";
assert(["https://dev.wowarcana.com","http://127.0.0.1:51965","http://127.0.0.1:3240"].includes(origin));
const browser = await chromium.launch();
try {
  for (const ru of [true,false]) for (const width of [320,390,1440]) {
    const page = await browser.newPage({viewport:{width,height:844},reducedMotion:"reduce"});
    const errors = [];
    page.on("pageerror",error=>errors.push(error.name));
    page.setDefaultTimeout(12000);
    const ready = page.waitForResponse(r=>r.url()===origin+"/api/wow/forever/auction");
    await page.goto(origin+(ru?"/ru":"")+"/wow/forever/auction");
    const options = await (await ready).json();
    await page.locator('#fa-profile option[value="mage-fire"]').waitFor({state:"attached"});
    const decline = page.getByRole("button",{name:ru?"Отклонить":"Decline"});
    if (await decline.count()) await decline.click();
    await page.evaluate(()=>document.fonts.ready);
    const submit = page.locator("#auction-search button[type=submit]");
    const checked = page.locator("#fa-slots input:checked");
    const overflow = ()=>page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
    const bottom = await submit.evaluate(el=>Math.round(el.getBoundingClientRect().bottom+scrollY));
    assert.equal(await overflow(),0);
    assert(await submit.isDisabled());
    assert.equal(await checked.count(),0);
    const icons = page.locator("#fa-slots img");
    assert.equal(await icons.count(),17);
    await icons.evaluateAll(images=>Promise.all(images.map(image=>image.decode())));
    await page.locator("#fa-slots button").click();
    assert.equal(await checked.count(),17);
    await page.locator("#fa-slots button").click();
    assert.equal(await checked.count(),0);
    await page.locator("#fa-slot-4").focus();
    await page.keyboard.press("Space");
    assert(await submit.isEnabled());
    await page.locator("#fa-source").selectOption("loot");
    assert(await submit.isDisabled());
    const raids = page.getByRole("button",{name:ru?/^Рейды ·/:/^Raids ·/});
    const dungeons = page.getByRole("button",{name:ru?/^Подземелья ·/:/^Dungeons ·/});
    for (const [button,kind] of [[raids,"raid"],[dungeons,"all"],[raids,"dungeon"]]) {
      await button.click();
      const ids = await page.locator('[id^="fa-location-"]:checked').evaluateAll(nodes=>nodes.map(el=>el.id.slice(12)));
      assert.deepEqual(ids.sort(),options.locations.filter(x=>x.count>0 && (kind==="all"||x.kind===kind)).map(x=>x.id).sort());
      assert(await submit.isEnabled());
      assert.equal(await overflow(),0);
    }
    await dungeons.click();
    assert(await submit.isDisabled());
    await page.locator("#fa-source").selectOption("combined");
    await page.locator("#fa-location-scholomance").click();
    assert(await submit.isEnabled());
    assert.equal(await checked.count(),1);
    assert.equal(await overflow(),0);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({locale:ru?"ru":"en",width,bottom,icons:17,groups:true,overflow:0}));
    await page.close();
  }
} finally { await browser.close(); }
