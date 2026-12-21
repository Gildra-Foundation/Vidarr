import {randomUUID} from "node:crypto";
import { test, expect, type Page } from "playwright/test";
import { parseFarmScope, sameFarmScope, type GearFarmScope } from "../../lib/wow/gearFarm/recovery";
const start = /^(Проверить добычу|Check the loot)$/;
const good = { itemId: 999001, entityId: "synthetic", name: "Synthetic useful proc", slotType: "TRINKET_1", currentItemId: 99,
  currentItemLevel: 200, encounterId: 1, encounterName: "Synthetic boss", verification: "simulated", itemLevel: 139, requiredLevel: 78,
  deltaDps: 1000, deltaPercent: 10, marginPercent: 0.3, stats: {}, effectsVerified: false };
const bad = [{ ...good, name: "Junk downgrade", itemId: 999002, deltaDps: -10 },
  { ...good, name: "Junk noise", itemId: 999003, deltaPercent: 0.1 },
  { ...good, name: "Junk unmeasured", itemId: 999004, verification: "variant_verified" },
  { ...good, name: "Junk ilvl", itemId: 999005, verification: "item_level", itemLevel: 300 }];
const location = { id: "synthetic", name: "Synthetic accessible dungeon", slug: "synthetic", difficulty: "normal", access: "level_condition_met",
  group: "dungeon", minLevel: 78, sourceUrl: "https://example.invalid", sourceVerifiedAt: "2026-10-24", lootItemsChecked: 5, variantsUnverified: 1 };
const result = (targets: unknown[]) => ({ character: { name: "Synthetic", level: 81, equippedItemLevel: 200, specId: 72 },
  activities: [{ ...location, targets }, { ...location, id: "locked", name: "Synthetic locked dungeon", access: "level_locked", minLevel: 90, targets: [good] }],
  coverage: { instancesChecked: 2, lootItemsChecked: 6, exactVariants: 5, simulations: 6, searchLimited: true },
  checkedAt: "2026-10-24T17:00:00Z", baselineDps: 10000, engine: "SimulationCraft synthetic-ui", profileFingerprint: "synthetic" });
type FixtureJob = { id: string; scope: GearFarmScope; clientRequestId: string; createdAt: number; expiresAt: number; status: string; result: unknown; progress: unknown; error: string | null };
async function mockFarm(page: Page, initial: unknown) {
  await page.setExtraHTTPHeaders({"x-fixture-user":randomUUID()});
  let saved: Record<string,unknown>[]=[];
  const state = { refusals:0, staleSaved:false, value: initial, job: null as FixtureJob | null, posts: [] as Record<string, unknown>[], deletes: 0, failPolls: 0 };
  await page.route("**/api/wow/gear-farm-plans**", async route => {
    const request = route.request(), params = new URL(request.url()).searchParams;
    if (state.staleSaved && params.has("savedId") && request.method()==="GET")
      return route.fulfill({json:{refreshRequired:true}});
    if (params.has("library")) return route.fulfill({json:{saved}});
    if (params.has("savedId") && request.method()==="DELETE") {
      saved=[]; return route.fulfill({json:{removed:true}});
    }
    if (request.method() === "POST") {
      const body = request.postDataJSON() as Record<string, unknown>;
      if(body.saveJobId){
        saved.push({id:"saved",jobId:body.saveJobId,label:body.label,choice:body.choice,scope:parseFarmScope(body)});
        return route.fulfill({json:{saved}});
      }
      state.posts.push(body);
      if (state.refusals > 0) {
        state.refusals--;
        return route.fulfill({status:429,json:{error:"plan_queue_full"}});
      }
      state.job = { id: `synthetic-job-${state.posts.length}`, scope: parseFarmScope(body), clientRequestId: String(body.clientRequestId),
        createdAt: Date.now(), expiresAt: Date.now() + 30 * 60_000, status: "completed", result: state.value, progress: null, error: null };
    } else {
      const scope = parseFarmScope({ ...Object.fromEntries(params),
        ...Object.fromEntries(["hero","myth","champion","veteran","charges"].filter(k=>params.has(k)).map(k=>[k,Number(params.get(k))])),
        depth: Number(params.get("depth")??0), thisWeek:params.has("thisWeek"), vault:params.has("vault"),
        excludedItems:params.get("excludedItems")?.split(",").map(Number), excludedBosses:params.get("excludedBosses")?.split(",").map(Number),
        excludedSources:params.get("excludedSources")?.split(","), ...(params.has("budgetGold") ? { budgetGold: Number(params.get("budgetGold")) } : {}), ...(params.has("selectedSlots") ? { selectedSlots: params.getAll("selectedSlots") } : {}), ...(params.has("mythicKeyLevel") ? { mythicKeyLevel: Number(params.get("mythicKeyLevel")) } : {}) });
      const owned = state.job;
      if (params.get("latest")==="1") return route.fulfill({json:{scope:owned?.scope}});
      const matches = owned && sameFarmScope(owned.scope, scope);
      if (request.method() === "DELETE") { state.deletes++; if (matches && owned) { owned.status = "cancelled"; owned.result = null; owned.progress = null; } }
      else if ((params.has("id") || params.has("clientRequestId")) && state.failPolls-- > 0) { await route.abort("failed"); return; }
      if (!matches) { await route.fulfill({ status: params.has("id") || params.has("clientRequestId") ? 404 : 200,
        json: params.has("id") || params.has("clientRequestId") ? { error: "plan_not_found" } : { job: null } }); return; }
    }
    if (state.job?.status !== "cancelled") {
      const value = state.value;
      Object.assign(state.job!, value && typeof value === "object" && "status" in value ? value : { status: "completed", result: value, progress: null, error: null });
    }
    const discovery = request.method() === "GET" && !params.has("id") && !params.has("clientRequestId");
    await route.fulfill({ json: discovery ? { job: state.job } : state.job });
  });
  return state;
}
test.beforeEach(async ({ page }) => {
  await page.route("**/api/**", route => route.abort());
  await page.route("**/api/wow/gear-progress",route=>route.continue());
});
test("show only significant attainable upgrades", async ({ page }, info) => {
  const errors: string[] = []; page.on("pageerror", error => errors.push(error.message));
  await mockFarm(page, result([good, ...bad]));
  await page.goto(`/?lang=${info.project.metadata.locale}`);
  await page.getByRole("button", { name: /^(Выбрать все|Select all)$/ }).click();
  await page.getByRole("button", { name: start }).focus(); await page.keyboard.press("Enter");
  await expect(page.locator("[data-farm-verification]")).toHaveCount(1);
  await page.locator("[data-farm-locations] > summary").click();
  const reward = page.getByRole("button", { name: /Synthetic useful proc/ }).last();
  await expect(reward).toBeVisible();
  await expect(page.getByText("Synthetic useful proc", { exact: true })).toHaveCount(0);
  await reward.focus();
  await expect(page.getByRole("tooltip")).toContainText("Synthetic useful proc");
  await expect(page.getByText(/Junk/)).toHaveCount(0);
  await expect(page.getByText("Synthetic locked dungeon")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: info.outputPath("confirmed-farm.png"), fullPage: true });
  expect(errors).toEqual([]);
});
test("empty results never suggest farming junk", async ({ page }, info) => {
  await mockFarm(page, result(bad));
  await page.goto(`/?lang=${info.project.metadata.locale}`);
  await page.getByRole("button", { name: /^(Выбрать все|Select all)$/ }).click(); await page.getByRole("button", { name: start }).click();
  await expect(page.getByRole("status")).toContainText(/Проверена часть|Only part of the loot/);
  await expect(page.locator("[data-farm-verification]")).toHaveCount(0);
  await expect(page.getByText("Synthetic accessible dungeon")).toHaveCount(0);
  await expect(page.getByText(/Junk/)).toHaveCount(0);
});
test("progress cancellation and server errors stay usable", async ({ page }, info) => {
  const state = await mockFarm(page, { status: "running", result: null, progress: { phase: "simulating", completed: 2, total: 31 }, error: null });
  await page.goto(`/?lang=${info.project.metadata.locale}`);
  await page.getByRole("button", { name: /^(Выбрать все|Select all)$/ }).click(); await page.getByRole("button", { name: start }).click();
  await expect(page.locator("progress + small")).toContainText("2 / 31");
  const cancel = page.getByRole("button", { name: /^(Отменить|Cancel)$/ });
  await cancel.focus(); await page.keyboard.press("Enter");
  await expect(page.getByRole("status")).toContainText(/Подбор отменён|Search cancelled/);
  await expect.poll(() => state.deletes).toBe(1);
  state.value = { status: "failed", result: null, progress: null, error: "simulation_unavailable" }; await page.getByRole("button", { name: start }).click();
  await expect(page.locator("[data-gear-farm]").getByRole("alert")).toContainText(/недоступен|unavailable/);
  await expect(page.getByRole("button", { name: start })).toBeEnabled();
});

test("navigation preserves work and restores its completed result", async ({ page }, info) => {
  const state = await mockFarm(page, { status: "running", result: null, progress: { phase: "simulating", completed: 2, total: 31 }, error: null });
  await page.goto(`/?lang=${info.project.metadata.locale}`);
  await page.getByRole("button", { name: /^(Выбрать все|Select all)$/ }).click(); await page.getByRole("button", { name: start }).click();
  await expect(page.locator("progress + small")).toContainText("2 / 31");
  await page.reload(); await expect(page.locator("progress + small")).toContainText("2 / 31");
  state.value = result([good]); await expect(page.locator("[data-farm-verification]")).toHaveCount(1);
  await page.reload(); await expect(page.locator("[data-farm-verification]")).toHaveCount(1);
  expect(state.posts).toHaveLength(1); expect(state.deletes).toBe(0);
  await page.getByRole("button", { name: "Change synthetic profile" }).click();
  await expect(page.locator("[data-farm-verification]")).toHaveCount(0);
  await expect(page.getByRole("button", { name: start })).toBeDisabled(); expect(state.deletes).toBe(0);
});
test("failed polling can reconnect without deleting or duplicating work", async ({ page }, info) => {
  const state = await mockFarm(page, { status: "running", result: null, progress: { phase: "simulating", completed: 2, total: 31 }, error: null });
  await page.goto(`/?lang=${info.project.metadata.locale}`);
  await page.getByRole("button", { name: /^(Выбрать все|Select all)$/ }).click(); state.failPolls = 3;
  await page.getByRole("button", { name: start }).click();
  await expect(page.locator("[data-gear-farm]").getByRole("alert")).toContainText(/Связь прервалась|Connection interrupted/, { timeout: 15_000 });
  state.value = result([good]); await page.getByRole("button", { name: /^(Подключиться снова|Reconnect)$/ }).click();
  await expect(page.locator("[data-farm-verification]")).toHaveCount(1);
  expect(state.posts).toHaveLength(1); expect(state.deletes).toBe(0);
});
test("difficulty and key settings isolate recovery and persist across reload", async ({ page }, info) => {
  const state = await mockFarm(page, result([good]));
  await page.goto(`/?lang=${info.project.metadata.locale}`);
  await page.getByRole("button", { name: /^(Выбрать все|Select all)$/ }).click(); await page.getByRole("button", { name: start }).click();
  await expect(page.locator("[data-farm-verification]")).toHaveCount(1);
  const dungeon = page.getByLabel(/^(Dungeon difficulty|Сложность подземелий)$/);
  await dungeon.selectOption("mythic-plus"); await expect(page.locator("[data-farm-verification]")).toHaveCount(0);
  const key = page.getByLabel(/^(Key level|Уровень ключа)$/); await key.selectOption("7");
  await page.getByLabel(/^(Raid difficulty|Сложность рейдов)$/).selectOption("heroic");
  await page.reload(); await expect(dungeon).toHaveValue("mythic-plus"); await expect(key).toHaveValue("7");
  await expect(page.getByLabel(/^(Raid difficulty|Сложность рейдов)$/)).toHaveValue("heroic");
  expect(state.deletes).toBe(0); await expect(page.locator("[data-farm-verification]")).toHaveCount(0);
  state.value = { ...result([]), activities: [{ ...location, difficulty: "mythic-plus", mythicKeyLevel: 7, unsupportedReason: "reward_sequence_unverified", targets: [] }], coverage: { instancesChecked: 1, lootItemsChecked: 0, exactVariants: 0, simulations: 0, searchLimited: true, unsupportedSources: ["synthetic"] } };
  await page.getByRole("button", { name: start }).click();
  await expect(page.locator("[data-farm-unsupported]")).toContainText(/Mythic|Мифик/);
  expect(state.posts[1]).toMatchObject({ dungeonDifficulty: "mythic-plus", mythicKeyLevel: 7, raidDifficulty: "heroic" });
  expect(await page.getByRole("combobox").evaluateAll(controls => controls.every((control, index) => {
    const rect = control.getBoundingClientRect();
    const label = document.querySelector(`label[for="${CSS.escape(control.id)}"]`)?.getBoundingClientRect();
    const previous = controls[index - 1]?.getBoundingClientRect();
    return rect.height >= 44 && Boolean(label && label.bottom <= rect.top) &&
      (!previous || Math.abs(previous.left - rect.left) > 10 || previous.bottom <= label!.top);
  }))).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.evaluate(() => document.fonts.ready); await page.screenshot({ path: info.outputPath("unsupported-settings.png"), fullPage: true });
});

test("only checked equipment slots go to the loot search and recovery", async ({ page }, info) => {
  const state = await mockFarm(page, result([]));
  await page.goto(`/?lang=${info.project.metadata.locale}`);
  const checked = page.locator('[name="selectedSlots"]:checked');
  await expect(checked).toHaveCount(0);
  await expect(page.getByRole("button", { name: start })).toBeDisabled();
  await page.getByRole("button", { name: /^(Выбрать все|Select all)$/ }).click();
  await expect(checked).toHaveCount(16);
  await expect(page.getByRole("button", { name: start })).toBeEnabled();
  await page.getByRole("button", { name: /^(Снять выбор|Clear selection)$/ }).click();
  await page.reload();
  await expect(checked).toHaveCount(0);
  await expect(page.getByRole("button", { name: start })).toBeDisabled();
  await expect(page.locator('[data-upgrade-slot=FINGER_2] input')).toBeEnabled();
  await page.locator('[data-upgrade-slot=FINGER_2] label').click();
  await page.locator('[data-upgrade-slot=WRIST] label').click();
  const review = page.getByRole("button", { name: /^(Выбранные|Selected) 2/ });
  await review.focus();
  await page.keyboard.press("Space");
  await expect(review).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator("[data-upgrade-slot]")).toHaveCount(2);
  await expect(checked).toHaveCount(2);
  await review.click();
  await expect(page.locator("[data-upgrade-slot]")).toHaveCount(16);
  await expect(checked).toHaveCount(2);
  await page.getByRole("button", { name: start }).click();
  await expect.poll(() => state.posts.length).toBe(1);
  expect(state.posts[0].selectedSlots).toEqual(["WRIST", "FINGER_2"]);
  await page.reload();
  await expect(page.locator('[name="selectedSlots"]:checked')).toHaveCount(2);
  await expect(page.getByRole("status")).toBeVisible();
});

test("mixed route, gold limit, advanced settings and recovery", async ({page}, info) => {
  const ru = info.project.metadata.locale === "ru";
  const state = await mockFarm(page,{...result([good]), market:{status:"available",variants:3,measured:3},
    plan:{deltaDps:1234,deltaPercent:12.34,costCopper:250000,route:["synthetic"],
      items:[{activityId:"synthetic",target:good},{activityId:"auction",target:{...good,slotType:"TRINKET_2"},priceCopper:250000}]}});
  await page.goto(`/?lang=${info.project.metadata.locale}`);
  await page.getByRole("button",{name:/^(Выбрать все|Select all)$/}).click();
  await page.getByLabel(/^(Цель|Goal)$/).selectOption("dps");
  await page.locator("[data-farm-options] summary").click();
  await page.getByLabel(/^(Источники|Sources)$/).selectOption("combined");
  await page.getByLabel(/^(Бой|Encounter)$/).selectOption("aoe");
  await page.getByLabel(/^(Подбор|Search)$/).selectOption("full");
  await page.getByLabel(/^(Подобрать чары и камни|Include enchants and gems)$/).check();
  const budget = page.getByRole("spinbutton");
  await budget.fill("0");
  await expect(page.getByRole("button",{name:start})).toBeDisabled();
  await budget.fill("250");
  await page.getByRole("button",{name:start}).click();
  await expect(page.locator("[data-farm-plan]")).toContainText(ru?"Рынок":"Market");
  expect(state.posts[0]).toMatchObject({budgetGold:250,sources:"combined",enhancementMode:"enhanced",scenario:"aoe",mode:"full",objective:"dps"});
  await page.reload();
  await expect(page.locator("[data-farm-plan]")).toHaveCount(1);
  await expect(page.locator("[data-farm-plan] > ol > li")).toHaveCount(2);
  const runs=page.locator("[data-route-journal]");
  await runs.locator("summary").click();
  await runs.getByRole("spinbutton").fill("15");
  await runs.getByRole("button",{name:/Record run|Записать прохождение/}).click();
  await expect(runs.locator("ol")).toContainText("0/1");
  await page.reload();
  await runs.locator("summary").click();
  await expect(runs.locator("ol")).toContainText("0/1");
  await runs.getByRole("button",{name:/Undo last|Отменить последнее/}).click();
  await expect(runs.locator("ol")).toContainText(/No observations|Нет наблюдений/);
  await runs.locator("summary").click();
  await page.locator("[data-farm-options] summary").click();
  await expect(budget).toHaveValue("250");
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
  await page.screenshot({path:info.outputPath("mixed.png"),fullPage:true});
  await budget.fill("251");
  await expect(page.locator("[data-farm-plan]")).toHaveCount(0);
  expect(state.posts).toHaveLength(1);
});

test("filter bosses, switch sets locally, go deeper and skip one item",async({page},info)=>{
  const plan={deltaDps:1000,route:["synthetic"],costCopper:0,items:[{activityId:"synthetic",target:good}]};
  const state=await mockFarm(page,{...result([good]),coverage:{simulations:15,remaining:12,searchLimited:true},
    plan,alternatives:{cheap:plan,fast:{...plan,deltaDps:632},dps:plan}});
  await page.goto("/?lang="+info.project.metadata.locale);
  await page.getByRole("button",{name:/^(Выбрать все|Select all)$/}).click();
  const filters=page.locator("[data-farm-filters]");
  await filters.locator("> summary").click();
  await filters.getByRole("button",{name:/Только рейд|Raid only/}).click();
  await filters.getByLabel(/Пропустить убитых|Skip bosses/).check();
  await filters.locator("details summary").click();
  await filters.getByLabel(/Погребенные стражи|Entombed Sentinels/).uncheck();
  await page.getByRole("button",{name:start}).click();
  await page.locator("[data-farm-choice=fast]").click();
  await expect(page.locator("[data-farm-plan]")).toContainText("632");
  await page.locator("[data-farm-choice=cheap]").click();
  await page.locator("[data-farm-choice=dps]").click();
  expect(state.posts).toHaveLength(1);
  expect(state.posts[0]).toMatchObject({thisWeek:true,excludedBosses:[2874]});
  expect(state.posts[0].excludedSources).toHaveLength(10);
  await page.locator("[data-farm-continue]").click();
  await expect.poll(()=>state.posts.length).toBe(2);
  expect(state.posts[1].depth).toBe(1);
  await page.getByRole("button",{name:/Исключить и пересчитать|Exclude and recalculate/}).click();
  await expect.poll(()=>state.posts.length).toBe(3);
  expect(state.posts[2].excludedItems).toEqual([999001]);
  await page.reload();
  await expect(page.locator("[data-farm-plan]")).toBeVisible();
  expect(state.posts).toHaveLength(3);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
});

test("Vault isolates one possible reward and tank view never reports DPS gain",async({page},info)=>{
  const tank=["melee","magic","mixed"].map(profile=>{
    const before={profile,dtps:1100,dtpsStandardError:15,healing:420,absorption:78,deaths:0,samples:749};
    return {engine:"SimulationCraft synthetic-ui",before,after:{...before,dtps:profile==="magic"?1090:950}};
  });
  const candidate={...good,verification:"variant_verified",tank,roleGain:{metric:"stamina",gain:123,crit:-5,mastery:3,haste:4,versatility:0}};
  const risky={...candidate,slotType:"WRIST",itemId:999002,tank:tank.map(t=>({...t,
    after:{...t.after,dtps:t.after.profile==="magic"?1350:1000}}))};
  const state=await mockFarm(page,{...result([candidate,risky]),role:"tank"});
  await page.goto("/?lang="+info.project.metadata.locale);
  await page.getByRole("button",{name:/^(Выбрать все|Select all)$/}).click();
  await page.locator("[data-farm-options] summary").click();
  await page.getByLabel(/^(Источники|Sources)$/).selectOption("vault");
  await page.getByRole("button",{name:start}).click();
  const view=page.locator("[data-farm-role=tank]");
  await expect(view).toContainText("+123");
  await expect(view).not.toContainText("DPS");
  await expect(view).toContainText(/Сортировка по выносливости|Ranked by stamina/);
  await expect(view.locator("[data-tank-excluded]")).toHaveCount(2);
  const warning=view.locator("[data-tank-warning]");
  await expect(warning).toBeVisible();
  await expect(warning).toContainText(/Урона больше \(Магия огня\)|More damage taken \(Fire magic\)/);
  const summary=view.locator("summary").filter({hasText:"SimC"}).first();
  await summary.press("Enter");
  const ru=info.project.metadata.locale==="ru";
  await expect(view.getByText(ru?/Урона меньше/:/Less damage taken/).first()).toBeVisible();
  await expect(view.getByText(ru?/В пределах погрешности/:/Within margin of error/)).toBeVisible();
  await expect(view.getByText(/± 59 /).filter({visible:true})).toHaveCount(3);
  if(process.env.FARM_TANK_SHOTS)await view.screenshot({path:process.env.FARM_TANK_SHOTS+"/"+info.project.name+".png"});
  expect(state.posts[0]).toMatchObject({vault:true,dungeonDifficulty:"mythic-plus",mythicKeyLevel:2});
  expect(state.posts[0]).not.toHaveProperty("sources");
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
});

test("last search is explicit after a fresh tab and never repeats POST",async({page},info)=>{
  const state=await mockFarm(page,result([good]));
  await page.goto("/?lang="+info.project.metadata.locale);
  await page.getByRole("button",{name:/^(Выбрать все|Select all)$/}).click();
  await page.getByRole("button",{name:start}).click();
  await expect(page.locator("[data-farm-verification]")).toHaveCount(1);
  await page.evaluate(()=>sessionStorage.clear());
  await page.reload();
  await expect(page.locator('[name="selectedSlots"]:checked')).toHaveCount(0);
  await page.locator("[data-farm-last]").click();
  await expect(page.locator('[name="selectedSlots"]:checked')).toHaveCount(16);
  await expect(page.locator("[data-farm-verification]")).toHaveCount(1);
  expect(state.posts).toHaveLength(1);
});

test("crests, Catalyst, both targets, copy, obtained and named restore",async({page},info)=>{
  const t={...good,upgrade:{from:135,crest:"hero",cost:20,baseCost:40,npc:true},catalyst:{itemId:555,name:"Original"}};
  const plan={deltaDps:1000,route:["synthetic"],costCopper:0,items:[{activityId:"synthetic",target:t}],
    comparisons:{"single-target":{deltaDps:1000,significant:true},aoe:{deltaDps:832,significant:true}}};
  const state=await mockFarm(page,{...result([t]),plan,alternatives:{cheap:plan,fast:{...plan,deltaDps:632},dps:plan}});
  await page.addInitScript(()=>Object.defineProperty(navigator,"clipboard",{value:{writeText:async(text:string)=>sessionStorage.setItem("copied",text)}}));
  await page.goto("/?lang="+info.project.metadata.locale);
  await page.getByRole("button",{name:/^(Выбрать все|Select all)$/}).click();
  const resources=page.locator("[data-farm-resources]");
  await resources.locator("summary").click();
  await resources.locator("input").nth(2).fill("20");
  await resources.locator("input").last().fill("1");
  await page.getByRole("button",{name:start}).click();
  await expect(page.locator("[data-farm-compare]")).toContainText("832");
  expect(state.posts[0]).toMatchObject({hero:20,charges:1});
  await expect(page.getByText(/40 → 20.*(Цена NPC|NPC price)/).first()).toBeVisible();
  await expect(page.locator("[data-farm-priority]")).toBeVisible();
  await page.locator("[data-copy-plan]").click();
  expect(await page.evaluate(()=>sessionStorage.getItem("copied"))).toContain("Original");
  await page.route("**/api/wow/gear-progress",route=>route.abort(),{times:1});
  await page.getByLabel(/Уже получил|Obtained/).click();
  await expect(page.getByText(/Проверьте отметки|Review the latest checks/)).toBeVisible();
  await expect(page.getByLabel(/Уже получил|Obtained/)).not.toBeChecked();
  await page.getByLabel(/Уже получил|Obtained/).check();
  await expect(page.locator("[data-copy-plan]")).toHaveCount(0);
  await page.locator("[data-farm-choice=fast]").click();
  const library=page.locator("[data-farm-library]");
  await library.locator("summary").click();
  await library.locator("input").fill("My set");
  await library.getByRole("button",{name:/^(Сохранить|Save)$/}).click();
  await expect(library.getByText("My set",{exact:true})).toBeVisible();
  await page.evaluate(()=>sessionStorage.clear());
  await page.reload();
  await library.locator("summary").click();
  await library.getByText("My set",{exact:true}).click();
  await expect(page.locator("[data-farm-plan]")).toContainText("632");
  await expect(page.getByLabel(/Уже получил|Obtained/)).toBeChecked();
  await library.getByRole("button",{name:/Удалить My set|Delete My set/}).click();
  await expect(library.getByText("My set",{exact:true})).toHaveCount(0);
  expect(state.posts).toHaveLength(1);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
});

test("a stale saved loadout keeps the selected alternative after recomputing",async({page},info)=>{
  const plan={deltaDps:1000,route:["synthetic"],costCopper:0,items:[{activityId:"synthetic",target:good}]};
  const data=(deltaDps:number)=>({...result([good]),plan,alternatives:{cheap:plan,fast:{...plan,deltaDps},dps:plan}});
  const state=await mockFarm(page,data(632));
  await page.goto("/?lang="+info.project.metadata.locale);
  await page.getByRole("button",{name:/^(Выбрать все|Select all)$/}).click();
  await page.getByRole("button",{name:start}).click();
  await page.locator("[data-farm-choice=fast]").click();
  const library=page.locator("[data-farm-library]");
  await library.locator("summary").click();
  await library.locator("input").fill("Route");
  await library.getByRole("button",{name:/^(Сохранить|Save)$/}).click();
  await expect(library.getByText("Route",{exact:true})).toBeVisible();
  await page.locator("[data-farm-choice=dps]").click();
  state.staleSaved=true;
  state.value=data(777);
  await library.getByText("Route",{exact:true}).click();
  await expect(page.locator("[data-farm-plan]")).toContainText("777");
  await expect(page.locator("[data-farm-choice=fast]")).toHaveAttribute("aria-pressed","true");
  expect(state.posts).toHaveLength(2);
});

test("queue refuses once, admits under the same id and updates the position",async({page},info)=>{
  const state=await mockFarm(page,{status:"queued",queuePosition:3,result:null});
  state.refusals=1;
  await page.goto("/?lang="+info.project.metadata.locale);
  await page.getByRole("button",{name:/^(Выбрать все|Select all)$/}).click();
  await page.getByRole("button",{name:start}).click();
  const status=page.getByRole("status");
  await expect(status).toContainText(/Очередь заполнена|Queue full/);
  await expect(status).toContainText(/очереди · 3|position · 3/,{timeout:12000});
  state.value={status:"queued",queuePosition:1,result:null};
  await expect(status).toContainText(/очереди · 1|position · 1/);
  state.value=result([good]);
  await expect(page.locator("[data-farm-verification]")).toHaveCount(1);
  expect(state.posts).toHaveLength(2);
  expect(state.posts[0].clientRequestId).toBe(state.posts[1].clientRequestId);
});

test("continue with only combinations left and stop when exhausted",async({page},info)=>{
  const data=(moreSets:boolean,checkedSets:number)=>({...result([good]),coverage:{
    simulations:20,remaining:0,moreMarket:false,moreSets,checkedSets,searchLimited:true}});
  const state=await mockFarm(page,data(true,64));
  await page.goto("/?lang="+info.project.metadata.locale);
  await page.getByRole("button",{name:/^(Выбрать все|Select all)$/}).click();
  await page.getByRole("button",{name:start}).click();
  const next=page.locator("[data-farm-continue]");
  await expect(next).toContainText(/Проверить ещё комплекты|Check more sets/);
  await expect(page.locator("[data-checked-sets]")).toContainText("64");
  state.value=data(false,80);
  await next.click();
  await expect(page.locator("[data-checked-sets]")).toContainText("80");
  await expect(next).toHaveCount(0);
  expect(state.posts.map(row=>row.depth??0)).toEqual([0,1]);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
});

test("two browsers, conflict, logout and edition isolation",async({browser,baseURL})=>{
  const alice=randomUUID(), bob=randomUUID();
  const first=await browser.newContext({baseURL}),second=await browser.newContext({baseURL});
  try {
    const read=async(context:typeof first,account:string,change:object={},edition="retail")=>{
      const response=await context.request.post("/api/wow/gear-progress",{headers:{"x-fixture-user":account},
        data:{edition,profile:"shared",...change}});
      return {code:response.status(),...await response.json()};
    };
    const stale=await read(second,alice);
    expect(stale.code).toBe(200);
    expect((await read(first,alice,{version:stale.version,id:130,obtained:true})).done).toEqual([130]);
    expect((await read(second,alice,{version:stale.version,id:14,obtained:true})).code).toBe(409);
    expect((await read(second,bob)).done).toEqual([]);
    expect((await read(second,alice,{},"forever")).done).toEqual([]);
    expect((await read(first,"")).code).toBe(401);
    const fresh=await read(second,alice);
    expect(fresh.done).toEqual([130]);
    expect((await read(second,alice,{version:fresh.version,id:130,obtained:false})).code).toBe(200);
    const clear=await read(first,alice);
    expect(clear.done).toEqual([]);
    const visit={id:"test:heroic",seconds:480,tracked:[130,14],drops:[14]};
    const recorded=await read(second,alice,{version:clear.version,visit});
    expect(recorded.code).toBe(200);
    expect((await read(first,alice)).visits).toEqual([visit]);
    expect((await read(first,bob)).visits).toEqual([]);
    expect((await read(second,alice,{},"forever")).visits).toEqual([]);
    expect((await read(first,alice,{version:clear.version,visit:"undo"})).code).toBe(409);
    expect((await read(first,alice,{version:recorded.version,visit:"undo"})).visits).toEqual([]);
  } finally {await first.close();await second.close();}
});

test("saved loadouts show localized slot, sources and costs, and suppress incompatible DPS",async({page},info)=>{
  await mockFarm(page,result([good]));
  const ru=info.project.metadata.locale==="ru";
  const saved=["First","Second","Third"].map((label,i)=>({
    id:"plan-"+i,label,jobId:"job-"+i,snapshot:{
      edition:"retail",engine:"SimulationCraft synthetic-ui",profile:"synthetic",scenario:i===2?"aoe":"single-target",
      baseline:10000,dps:11000+25*i,cost:i*30000,asOf:"2026-10-24T17:00:00Z",
      changes:[{slot:"TRINKET_1",name:"Item "+i,variant:String(i),source:i?"#12345":"Synthetic dungeon",price:i*30000}]
    }
  }));
  await page.route("**/api/wow/gear-farm-plans**",route=>new URL(route.request().url()).searchParams.has("library")
    ?route.fulfill({json:{saved}}):route.fallback());
  await page.goto("/?lang="+info.project.metadata.locale);
  const library=page.locator("[data-farm-library]");
  await library.locator("summary").click();
  const pick=library.getByRole("checkbox");
  await expect(pick).toHaveCount(3);
  await pick.nth(0).check();
  await pick.nth(1).check();
  await expect(pick.nth(2)).toBeDisabled();
  const comparison=library.locator("[data-gear-comparison]");
  for(const label of [ru?"Аксессуар 1":"Trinket 1","Synthetic dungeon","#12345","DPS · Δ 25",ru?"Δ 3 зол.":"Δ 3 g"])
    await expect(comparison).toContainText(label);
  await pick.nth(1).uncheck();
  await pick.nth(2).check();
  await expect(comparison).not.toContainText("DPS · Δ");
  await expect(comparison).toContainText(ru?"Сравнение DPS недоступно":"DPS cannot be compared");
  await expect(comparison).toContainText("Item 2");
  expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBe(0);
});

test.describe("Weekly reward import",()=>{
  test.use({timezoneId:"Europe/Warsaw"});
  test("the browser sends its timezone and the inventory route keeps the export private",async({page},info)=>{
    await mockFarm(page,result([good]));
    const ru=info.project.metadata.locale==="ru";
    await page.route("**/api/wow/gear-inventory?*",route=>route.continue());
    await page.goto(`/?lang=${info.project.metadata.locale}`);
    const panel=page.locator("details").filter({has:page.locator('textarea[aria-label="SimC"]')}).last();
    await panel.locator("summary").first().click();
    const text=panel.locator("textarea");
    await expect(panel).toContainText("/simc debug");
    const now=await page.evaluate(()=>new Date().toLocaleString("sv-SE").slice(0,16));
    const sample=`# Alpha - Fire - ${now} - EU/Test Realm
# SimC Addon 12.1.0
# WoW 12.1.7.71319, TOC 120107
mage="Alpha"
level=90
region=eu
server=test_realm
head=,id=15
### Gear from Bags
# upgrade_levels=5:3:c#3445#10#1:/6:6:c#3445#20#0:
# hands=,id=159337,bonus_id=12844
### Weekly Reward Choices
# neck=,id=99,bonus_id=70`;
    await text.fill(sample.replace(now,"2020-01-01 10:00"));
    const stale=page.waitForResponse(r=>r.url().includes("/api/wow/gear-inventory?"));
    await panel.getByRole("button",{name:ru?"Импортировать":"Import",exact:true}).click();
    expect((await stale).status()).toBe(400);
    await expect(panel.getByRole("status")).toContainText(ru?"дату экспорта":"export date");
    await text.fill(sample);
    const reply=page.waitForResponse(r=>r.url().includes("/api/wow/gear-inventory?"));
    await panel.getByRole("button",{name:ru?"Импортировать":"Import",exact:true}).click();
    const response=await reply;
    expect(response.status()).toBe(200);
    expect(response.request().headers()["x-export-timezone"]).toBe("Europe/Warsaw");
    expect(response.headers()["cache-control"]).toContain("no-store");
    const payload=await response.json();
    expect(payload).toMatchObject({bags:1,vault:1,skipped:0,npcPrices:1});
    expect(JSON.stringify(payload)).not.toMatch(/Alpha|Test Realm|159337|exportedAt|upgrade_levels|discounted/);
    await expect(text).toHaveValue("");
    await expect(panel.getByRole("status")).toContainText(ru?"Хранилище · 1":"Vault · 1");
    await expect(panel.getByRole("status")).toContainText(ru?"Цены NPC · 1":"NPC prices · 1");
    if(process.env.FARM_NPC_SHOTS)await panel.screenshot({path:process.env.FARM_NPC_SHOTS+"/"+info.project.name+".png"});
    await panel.getByRole("button",{name:ru?"Удалить импорт":"Remove import"}).click();
    await expect(panel.getByRole("status")).toHaveCount(0);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  });
});

test("weekly reset hides obsolete personal rewards without submitting a new search",async({page},info)=>{
  const now=new Date();
  await page.clock.install({time:now});
  const state=await mockFarm(page,{...result([good]),inventory:{vault:true,verified:1,skipped:0},
    week:{killed:[],resetAt:new Date(now.getTime()+120000).toISOString()}});
  await page.goto("/?lang="+info.project.metadata.locale);
  await page.getByRole("button",{name:/^(Выбрать все|Select all)$/}).click();
  await page.locator("[data-farm-options] summary").click();
  await page.getByLabel(/^(Источники|Sources)$/).selectOption("vault");
  await page.getByRole("button",{name:start}).click();
  await expect(page.locator("[data-farm-verification]")).toHaveCount(1);
  await expect(page.locator("[data-week-reset]")).toHaveCount(0);
  await page.clock.fastForward(121000);
  await expect(page.locator("[data-week-reset]")).toContainText("/simc");
  await expect(page.locator("[data-farm-verification]")).toHaveCount(0);
  await expect(page.getByRole("button",{name:start})).toBeEnabled();
  expect(state.posts).toHaveLength(1);
});

test("reimport and deletion replace all crest balances without resetting slot choices",async({page},info)=>{
  const state=await mockFarm(page,result([good]));
  const ru=info.project.metadata.locale==="ru";
  let release!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  let first=true;
  await page.route("**/api/wow/gear-inventory?*",async route=>{
    if(first){first=false;await gate;}
    await route.continue();
  });
  await page.goto("/?lang="+info.project.metadata.locale);
  const panel=page.locator("details").filter({has:page.locator('textarea[aria-label="SimC"]')}).last();
  await panel.locator("summary").first().click();
  const field=panel.locator("textarea");
  const save=panel.getByRole("button",{name:ru?"Импортировать":"Import",exact:true});
  const resources=page.locator("[data-farm-resources]");
  await resources.locator("summary").click();
  const counts=resources.locator("input");
  await counts.nth(1).fill("80");
  const raw=`# SimC Addon 12.1.0
# WoW 12.1.7.71319, TOC 120107
mage="Alpha"
level=90
region=eu
server=test_realm
head=,id=15
`;
  await field.fill(raw+"# upgrade_currencies=c:3445:40/c:3446:60\n# catalyst_currencies=3465:2");
  await save.click();
  await page.getByRole("button",{name:/^(Выбрать все|Select all)$/}).click();
  release();
  await expect(field).toHaveValue("");
  await expect(counts.nth(1)).toHaveValue("");
  await expect(counts.nth(2)).toHaveValue("40");
  await expect(counts.last()).toHaveValue("2");
  await field.fill(raw+"# upgrade_currencies=c:3443:20/c:3443:70");
  await save.click();
  await expect(panel.getByRole("status")).toContainText(/Не удалось|Could not/);
  await expect(counts.nth(2)).toHaveValue("40");
  await field.fill(raw+"# upgrade_currencies=c:3443:20\n# catalyst_currencies=3465:0");
  await save.click();
  await expect(counts.first()).toHaveValue("20");
  for(let i=1;i<5;i++)await expect(counts.nth(i)).toHaveValue("");
  await page.reload();
  await expect(resources.locator("summary")).toContainText(/20/);
  await panel.locator("summary").first().click();
  await panel.getByRole("button",{name:ru?"Удалить импорт":"Remove import"}).click();
  await expect(resources.locator("summary")).not.toContainText(/20/);
  await page.getByRole("button",{name:start}).click();
  await expect.poll(()=>state.posts.length).toBe(1);
  for(const key of ["importId","veteran","champion","hero","myth","charges"])expect(state.posts[0]).not.toHaveProperty(key);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});

import {masteryFixtures} from "./masteryFixtures";
const healerControl=masteryFixtures(264).filter(t=>[273781,273775,251145,251125].includes(t.itemId));
test("healer routes omit weaker swaps and prefer the safe item in the same slot",async({page},info)=>{
  const candidates=healerControl.map(row=>({...good,...row,verification:"variant_verified",deltaDps:undefined,deltaPercent:undefined,
    name:"Control "+row.itemId, encounterName:"Control "+row.itemId}));
  const safe=candidates.filter(t=>t.itemId===251125);
  const risks=candidates.filter(t=>t.itemId!==251125);
  const response={...result([]),role:"healer",activities:[{...location,name:"Risk only",targets:risks},
    {...location,id:"second",name:"Safe",targets:safe}]};
  await mockFarm(page,response);
  await page.goto("/?lang="+info.project.metadata.locale);
  await page.getByRole("button",{name:/^(Выбрать все|Select all)$/}).click();
  await page.getByRole("button",{name:start}).click();
  const view=page.locator("[data-farm-role=healer]");
  await expect(view).toBeVisible();
  await expect(view).not.toContainText("DPS");
  const priority=view.locator("[data-farm-priority]");
  await expect(priority).toContainText("Safe");
  await expect(priority).not.toContainText("Risk only");
  await expect(view.locator("ol > li").filter({hasText:"Control 251125"})).toHaveCount(1);
  await expect(view.locator("ol > li").filter({hasText:"Control 251145"})).toHaveCount(0);
  const warning=view.locator("[data-healing-warning]");
  await expect(warning).toHaveCount(2);
  await expect(warning.first()).toHaveCSS("display","block");
  const gain=view.locator("strong").filter({hasText:"HPS"}).first();
  expect(await warning.first().evaluate(e=>getComputedStyle(e).color)).not.toBe(await gain.evaluate(e=>getComputedStyle(e).color));
  await expect(view.locator("[data-healing-limited]")).toHaveCount(2);
  await expect(warning.filter({hasText:/Слабее лечение в обоих|Less healing in both/})).toBeVisible();
  await expect(warning.filter({hasText:/Слабее лечение одной цели|Less single-target healing/})).toBeVisible();
  await view.locator("summary").filter({hasText:/Лечение одной цели|Single-target and party/}).first().press("Enter");
  await expect(view.getByText(/Лечение и поглощение|Healing and absorbs/).filter({visible:true})).toHaveCount(2);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
  if(process.env.FARM_HEALER_SHOTS)await view.screenshot({path:process.env.FARM_HEALER_SHOTS+"/"+info.project.name+".png"});
});

import tankAlternatives from "./tank-alternatives.json";
test("tank fallback keeps the accepted item in both the slot and dungeon priority",async({page},info)=>{
  // The actual DEV measurements are safe to replay without the character.
  // Optional images are the three public DEV icon responses saved by item ID.
  const media=process.env.FARM_TANK_MEDIA;
  if(media)for(const id of [244553,251153,159327]){
    await page.route("**/api/wow/transmog/icon?item="+id,route=>
      route.fulfill({path:media+"/"+id+".jpg",contentType:"image/jpeg"}));
  }
  const [risk,safe]=tankAlternatives.map(t=>({...good,...t,entityId:String(t.itemId),name:"Control "+t.itemId,
    currentItemId:244553,currentItemLevel:292,currentItem:{itemId:244553,name:"Control 244553",itemLevel:292,slotType:"FEET"},
    deltaDps:undefined,deltaPercent:undefined,marginPercent:undefined}));
  const ru=info.project.metadata.locale==="ru";
  const accepted=ru?"Берлога Налоракка":"Den of Nalorakk";
  const rejected=ru?"Храм Сетралисс":"Temple of Sethraliss";
  await mockFarm(page,{...result([]),role:"tank",activities:[
    {...location,name:rejected,targets:[risk]},{...location,id:"alternative",name:accepted,targets:[safe]}]});
  await page.goto("/?lang="+info.project.metadata.locale);
  await page.getByRole("button",{name:/^(Выбрать все|Select all)$/}).click();
  await page.getByRole("button",{name:start}).click();
  const view=page.locator("[data-farm-role=tank]");
  const priority=view.locator("[data-farm-priority]");
  await expect(priority).toContainText(accepted);
  await expect(priority).not.toContainText(rejected);
  const newItem=view.getByRole("button",{name:/^Control 251153,/});
  const oldItem=view.getByRole("button",{name:/^Control 244553,/});
  for(const item of [oldItem,newItem]){
    await expect(item).toBeVisible();
    if(media)await item.locator("img").evaluate(async img=>{
      if(!(img instanceof HTMLImageElement))throw Error("Expected an item image");
      await img.decode();
      if(img.naturalWidth!==56||img.naturalHeight!==56)throw Error("Wrong tank icon size");
    });
  }
  await expect(view.getByRole("button",{name:/^Control 159327,/})).toHaveCount(0);
  await expect(view).not.toContainText("DPS");
  await view.locator("summary").filter({hasText:"SimC"}).press("Enter");
  await expect(view.getByText(ru?/Урона меньше/:/Less damage taken/).first()).toBeVisible();
  await expect(view.locator("[data-tank-warning]")).toHaveCount(0);
  await expect(view.locator("[data-tank-excluded]")).toHaveCount(0);
  await expect(view.getByText(ru?"Ближний бой и магия":"Melee and magic",{exact:true})).toBeVisible();
  await expect(view.getByText(/0 → 0 \/ 3745/)).toBeVisible();
  await page.evaluate(()=>document.fonts.ready.then(()=>true));
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
  if(process.env.FARM_FALLBACK_SHOTS)await view.screenshot({path:process.env.FARM_FALLBACK_SHOTS+"/"+info.project.name+".png"});
});

import holyPriest from "./holy-priest.json";
test("Holy priest shows selected casts and excludes a single-target loss",async({page},info)=>{
  const ru=info.project.metadata.locale==="ru";
  const media=process.env.FARM_HOLY_MEDIA;
  const activities=holyPriest.map(t=>{
    const name=t.itemId===251127?(ru?"Закоулок душегубов":"Murder Row"):t.itemId===159259?(ru?"Храм Сетралисс":"Temple of Sethraliss"):(ru?"Алтарь Клыков":"Altar of Fangs");
    const target={...good,...t,entityId:String(t.itemId),deltaDps:undefined,deltaPercent:undefined,name:"Control "+t.itemId,
      encounterName:"Control "+t.itemId,currentItem:{itemId:t.currentItemId,name:"Control "+t.currentItemId,
        itemLevel:t.currentItemLevel,slotType:t.slotType}};
    return {...location,id:String(t.itemId),name,targets:[target]};
  });
  await mockFarm(page,{...result([]),role:"healer",activities});
  if(media)for(const t of holyPriest)for(const id of [t.itemId,t.currentItemId]){
    await page.route("**/api/wow/transmog/icon?item="+id,route=>
      route.fulfill({path:media+"/"+id+".jpg",contentType:"image/jpeg"}));
  }
  await page.goto("/?lang="+info.project.metadata.locale);
  await page.getByRole("button",{name:/^(Выбрать все|Select all)$/}).click();
  await page.getByRole("button",{name:start}).click();
  const view=page.locator("[data-farm-role=healer]");
  const priority=view.locator("[data-farm-priority]");
  await expect(priority).toContainText(activities[1].name);
  await expect(priority).not.toContainText(activities[0].name);
  await expect(priority).not.toContainText(activities[2].name);
  await expect(view.locator("[data-healing-warning]").filter({hasText:/Слабее лечение одной цели|Less single-target healing/})).toBeVisible();
  await expect(view.locator("[data-echo-loss]")).toContainText(ru?"Слабее лечение группы":"Less party healing");
  const slot=view.locator("ol > li").filter({hasText:"Control 159259"});
  await slot.locator("summary").filter({hasText:/Лечение одной цели|Single-target and party/}).press("Enter");
  await expect(slot.locator("[data-echo-hps]")).toHaveCount(2);
  await expect(slot.locator("[data-echo-hps]").last()).toContainText(ru?"С «Эхом Света»":"With Echo of Light");
  await expect(slot.locator("[data-echo-hps]").last()).toContainText(/HPS/);
  await expect(slot).toContainText(ru?"Безмятежность × 5":"Serenity × 5");
  await expect(slot).toContainText(ru?"Безмятежность на союзников":"Serenity healing on other allies");
  await expect(slot).not.toContainText(/Молитва исцеления|Prayer of Healing/);
  await expect(slot).toContainText(ru?"часть выбранных талантов":"some selected talents");
  if(media)for(const t of holyPriest)for(const id of [t.itemId,t.currentItemId]){
    const item=view.getByRole("button",{name:new RegExp("^Control "+id+",")});
    await item.locator("img").evaluate(async img=>{
      if(!(img instanceof HTMLImageElement))throw Error("Expected an item image");
      await img.decode();
      if(img.naturalWidth!==56||img.naturalHeight!==56)throw Error("Wrong Holy priest icon size");
    });
  }
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
  if(process.env.FARM_HOLY_SHOTS)await view.screenshot({path:process.env.FARM_HOLY_SHOTS+"/"+info.project.name+".png"});
});

import masteryMedia from "./mastery-media.json";

for(const [spec,item,keys] of [
  [65,251133,["halfLight","fullLight"]],[105,268240,["firstHot","allHots"]],
  [256,251173,["grace"]],[264,159380,["deep"]],[270,251135,["gust"]],[1468,251145,["halfLife","fullLife"]],
] as const){
  test("mastery reverses a positive baseline for "+spec,async({page},info)=>{
    const targets=masteryFixtures(spec);
    const safeId=({65:193728,105:159327,256:251154,264:159388,270:159327,1468:273781})[spec];
    const activities=[item,safeId].map(id=>{
      const t=targets.find(x=>x.itemId===id)!;
      const source=masteryMedia.find(x=>x.spec===spec&&x.itemId===id)!;
      expect(t.currentItemId).toBe(source.currentItemId);
      return {...location,id:String(id),name:"Source "+id,targets:[{...good,...t,itemLevel:source.itemLevel,
        currentItem:{itemId:t.currentItemId,name:"Control "+t.currentItemId,itemLevel:source.currentItemLevel,slotType:t.slotType},
        deltaDps:undefined,deltaPercent:undefined,
        entityId:String(id),name:"Control "+id,encounterName:"Control "+id}]};
    });
    await mockFarm(page,{...result([]),role:"healer",activities});
    const media=process.env.FARM_MASTERY_MEDIA;
    const icons=activities.flatMap(a=>a.targets.flatMap(t=>[t.itemId,t.currentItemId]));
    if(media)for(const id of icons)await page.route("**/api/wow/transmog/icon?item="+id,route=>
      route.fulfill({path:media+"/"+id+".jpg",contentType:"image/jpeg"}));
    await page.goto("/?lang="+info.project.metadata.locale);
    await page.getByRole("button",{name:/^(Выбрать все|Select all)$/}).click();
    await page.getByRole("button",{name:start}).click();
    const view=page.locator("[data-farm-role=healer]");
    const priority=view.locator("[data-farm-priority]");
    await expect(priority).toContainText("Source "+safeId);
    await expect(priority).not.toContainText("Source "+item);
    const slot=view.locator("ol > li").filter({hasText:"Control "+item});
    await expect(slot.locator("[data-mastery-loss]")).toContainText(info.project.metadata.locale==="ru"?"С искусностью":"With mastery");
    await slot.locator("summary").filter({hasText:/Лечение одной цели|Single-target and party/}).press("Enter");
    await expect(slot.locator("[data-mastery-case]")).toHaveCount(keys.length*2);
    for(const key of keys)await expect(slot.locator('[data-mastery-case="'+key+'"]')).toHaveCount(2);
    await expect(slot).not.toContainText(/NaN|undefined|Excludes talents, mastery|Без талантов, искусности/);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
    if(media)for(const id of icons){
      const icon=view.getByRole("button",{name:new RegExp("^Control "+id+",")}).locator("img");
      await icon.evaluate(async img=>{
        if(!(img instanceof HTMLImageElement))throw Error("Expected an item image");
        await img.decode();
        if(img.naturalWidth!==56||img.naturalHeight!==56)throw Error("Unexpected item icon size");
      });
    }
    if(process.env.FARM_MASTERY_SHOTS)await view.screenshot({path:process.env.FARM_MASTERY_SHOTS+"/"+spec+"-"+info.project.name+".png"});
  });
}

test("busy simulation preserves slots and permits a fresh search without stale results", async ({page},info) => {
  const state = await mockFarm(page, {status:"failed", error:"simulation_busy", result:null, progress:null});
  const ru = info.project.metadata.locale === "ru";
  await page.goto(`/?lang=${info.project.metadata.locale}`);
  const panel = page.locator("[data-gear-farm]");
  const search = page.getByRole("button", {name:start});
  await page.getByRole("button", {name:/^(Выбрать все|Select all)$/}).click();
  await search.click();
  const alert = panel.getByRole("alert");
  await expect(alert).toHaveText(ru ? "Сервис расчёта занят. Повторите поиск через минуту." :
    "Simulation service is busy. Try again in a minute.");
  await expect(panel.locator("[data-farm-verification]")).toHaveCount(0);
  await expect(search).toBeEnabled();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  if (process.env.FARM_BUSY_SHOTS) {
    await page.evaluate(() => document.fonts.ready);
    await panel.screenshot({path:process.env.FARM_BUSY_SHOTS+"/"+info.project.name+".png"});
  }
  state.value = result([good]);
  await search.press("Enter");
  await expect(panel.locator("[data-farm-verification]")).toHaveCount(1);
  await expect(alert).toHaveCount(0);
  expect(state.posts).toHaveLength(2);
  expect(state.posts[1].clientRequestId).not.toBe(state.posts[0].clientRequestId);
  expect(state.posts[1].selectedSlots).toEqual(state.posts[0].selectedSlots);
});

test("chest search reports a verdict beside the button after progress, with no silent empty states",async({page},info)=>{
  const ru=info.project.metadata.locale==="ru";
  const state=await mockFarm(page,{status:"running",result:null,progress:{phase:"simulating",completed:1,total:2}});
  await page.goto("/?lang="+info.project.metadata.locale);
  const panel=page.locator("[data-gear-farm]");
  const button=panel.getByRole("button",{name:start});
  const outcome=panel.locator("[data-farm-outcome]");
  await panel.locator('[data-upgrade-slot="CHEST"] input').check();
  await button.click();
  await expect(panel.locator("progress + small")).toContainText("1 / 2");
  expect(state.posts[0].selectedSlots).toEqual(["CHEST"]);
  const none=result([]);
  const chest={...good,slotType:"CHEST"};
  state.value={...none,activities:[{...location,variantsUnverified:0,targets:[{...chest,deltaDps:-10}]}],
    coverage:{...none.coverage,searchLimited:false}};
  await expect(outcome).toHaveText(ru?"Грудь · Среди проверенных вещей улучшений нет.":"Chest · No upgrades among the items checked.");
  expect(await outcome.evaluate(el=>Boolean(el.compareDocumentPosition(document.querySelector("[data-upgrade-slot]")!)&Node.DOCUMENT_POSITION_FOLLOWING))).toBe(true);
  await page.evaluate(()=>document.fonts.ready);
  if(process.env.FARM_CHEST_SHOTS)await panel.screenshot({path:process.env.FARM_CHEST_SHOTS+"/"+info.project.name+".png"});
  state.value={...none,activities:[],coverage:{...none.coverage,simulations:1}};
  await button.click();
  await expect(outcome).toContainText(ru?"Не удалось сравнить":"Could not compare");
  state.value={...none,coverage:{...none.coverage,simulations:0,exactVariants:0}};
  await button.click();
  await expect(outcome).toContainText(ru?"Не нашли, что можно пофармить":"No confirmed gear to farm");
  state.value=result([chest]);
  await button.click();
  await expect(outcome).toContainText(ru?"Грудь · Есть замена":"Chest · Upgrade found");
  await expect(panel.locator('[data-upgrade-slot="CHEST"]')).toHaveAttribute("data-replacement","true");
  state.value={status:"failed",result:null,error:null};
  await button.click();
  await expect(panel.getByRole("alert")).toBeVisible();
  await expect(outcome).toHaveCount(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});

test("equipped chest from the character menu keeps the result next to search",async({page},info)=>{
  const ru=info.project.metadata.locale==="ru";
  const state=await mockFarm(page,result([]));
  await page.goto("/?lang="+info.project.metadata.locale);
  await page.getByRole("button",{name:"Equip synthetic chest"}).click();
  const panel=page.locator("[data-gear-farm]");
  const chest=panel.locator('[data-upgrade-slot="CHEST"]');
  await expect(chest.locator("input")).toBeChecked();
  await expect(chest.locator("b")).not.toHaveText(/Пусто|Empty/);
  const search=panel.getByRole("button",{name:start});
  await search.click();
  const summary=panel.locator("[data-farm-outcome]");
  await expect(summary).toContainText(ru?"Грудь · Среди проверенных вещей улучшений нет.":"Chest · No upgrades among the items checked.");
  await expect(summary).toContainText(ru?"Проверена часть":"Only part");
  expect(state.posts[0].selectedSlots).toEqual(["CHEST"]);
  await page.evaluate(()=>document.fonts.ready);
  if(process.env.FARM_CHEST_SHOTS)await panel.screenshot({path:process.env.FARM_CHEST_SHOTS+"/equipped-"+info.project.name+".png"});
  state.value=result([{...good,slotType:"CHEST"}]);
  await search.click();
  await expect(chest).toHaveAttribute("data-replacement","true");
  await expect(summary).toContainText(ru?"Есть замена":"Upgrade found");
});

test("level 81 chest search explains locked raid and unverified dungeon access", async ({page},info) => {
  const ru=info.project.metadata.locale==="ru";
  const chest={...good,slotType:"CHEST",verification:"scaling_unverified"};
  const initial=result([]);
  const state=await mockFarm(page,{
    ...initial,
    activities:[
      {...location,variantsUnverified:0,targets:[]},
      {...location,id:"unverified",access:"unlock_unverified",unlockLevel:88,targets:[chest]},
      {...location,id:"raid",group:"raid",difficulty:"raid-finder",access:"level_locked",minLevel:90,targets:[]},
    ],
    coverage:{...initial.coverage,exactVariants:0,simulations:0},
  });
  await page.goto("/?lang="+info.project.metadata.locale);
  const panel=page.locator("[data-gear-farm]");
  await panel.locator('[data-upgrade-slot="CHEST"] input').check();
  await panel.getByRole("button",{name:start}).click();
  const outcome=panel.locator("[data-farm-outcome]");
  await expect(outcome).toContainText(ru?"Не нашли, что можно пофармить":"No confirmed gear to farm");
  await expect(outcome).toContainText(ru?"Уровень персонажа — 81":"Your character is level 81");
  await expect(outcome).toContainText(ru?"90-й уровень":"level 90");
  await expect(outcome).toContainText(ru?"не удалось подтвердить доступ":"could not be verified");
  await expect(panel.locator('[data-upgrade-slot="CHEST"]')).not.toHaveAttribute("data-replacement","true");
  expect(state.posts[0].selectedSlots).toEqual(["CHEST"]);
  if(process.env.FARM_CHEST_SHOTS){
    await page.evaluate(()=>document.fonts.ready);
    await outcome.screenshot({path:process.env.FARM_CHEST_SHOTS+"/"+info.project.name+".png"});
  }
});
