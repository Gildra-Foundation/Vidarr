const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const origin = process.env.ARCANA_URL || "http://127.0.0.1:3627";

async function check(browser, ru) {
  const page = await browser.newPage({ hasTouch: ru, isMobile: ru, viewport: { width: ru ? 320 : 1440, height: 940 } });
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(() => localStorage.setItem("gildra-consent", "declined"));
  const hero = (name, cls) => ({
    name, id: "forever-" + name, level: 60, realm: "Everlook", className: cls,
    profile: { player: { name, class: cls, race: "RaceOrc", level: 60, talentsString: "1--", equipment: { items: [{ id: 117 }] } } },
  });
  const main = hero("Arden","mage"), alt = hero("Kel","warrior");
  const payload = { edition: "forever", forever: { id: main.id }, imports: [main,alt], favorites: [], builds: [] };
  const doc = { kind: "character-settings", revision: 1, payload };
  await page.route("**/api/auth/status", r => r.fulfill({ json: { connected: true, owner: "fixture" } }));
  await page.route("**/api/wow/workspace**", r => {
    const req = r.request();
    if (req.url().includes("progress")) return r.fulfill({ json: { documents: [] } });
    if (req.method() === "PUT") {
      doc.payload = req.postDataJSON().payload;
      doc.revision++;
      return r.fulfill({ json: doc });
    }
    return r.fulfill({ json: { documents: [doc] } });
  });
  const submissions = [];
  await page.route("**/api/wow/forever/auction**", r => {
    if (r.request().method() === "POST") {
      submissions.push(r.request().postDataJSON());
      return r.fulfill({ status: 400, json: { error: "fixture" } });
    }
    return r.fulfill({ json: { houses: [{id:111,faction:1,name:"Alliance"}], profiles: [],
      locations: [{id:"ragefire-chasm",name:"Ragefire Chasm",kind:"dungeon",count:12}] } });
  });
  const path = (ru ? "/ru" : "") + "/account/forever/characters/" + alt.id;
  await page.goto(origin + path + "#upgrades", { waitUntil: "domcontentloaded", timeout: 90000 });
  const finder = page.locator('[data-arcana-finder="forever-Kel"]');
  const fit = async () => assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await finder.locator("#fa-slots").waitFor();
  await fit();
  const sources = finder.getByRole("radiogroup").first().getByRole("radio");
  await finder.locator("#fa-slot-0").click({force:true});
  for (const [index, source] of ["market","loot","combined"].entries()) {
    await sources.nth(index).click();
    if (index === 1) await finder.locator("#fa-location-ragefire-chasm").click({force:true});
    await fit();
    if (process.env.ARCANA_SHOTS && index === 0) await finder.screenshot({path:process.env.ARCANA_SHOTS+"/finder-"+ru+".jpg"});
    await Promise.all([
      page.waitForResponse(r => r.url().endsWith("/forever/auction") && r.request().method() === "POST"),
      finder.locator("button[type=submit]").click(),
    ]);
    assert.equal(submissions.at(-1)?.source,source);
    assert.deepEqual(submissions.at(-1).profile,alt.profile);
    assert.deepEqual(submissions.at(-1).locations,index ? ["ragefire-chasm"] : []);
  }
  assert.deepEqual(errors,[]);
  console.log(path, "OK");
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try { for (const ru of [false,true]) await check(browser, ru); }
  finally { await browser.close(); }
})();
