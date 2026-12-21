// Disposable Next dev only. Both processes must use the same ephemeral test secret.
import assert from "node:assert/strict";
import { encode } from "next-auth/jwt";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright-core";
import { copyFileSync, mkdirSync, rmdirSync, unlinkSync } from "node:fs";
const base = "http://127.0.0.1:3281";
const secret = process.env.GILDRA_TEST_SECRET;
assert.ok(secret && secret.length >= 32);
const dir = new URL("../app/(site)/dev/rotation-fixture/", import.meta.url);
const file = new URL("page.tsx", dir);
const browser = await chromium.launch();
const context = await browser.newContext();
const page = await context.newPage();
const account = randomUUID();
async function session(farmAccount) {
  const name = "authjs.session-token";
  const value = await encode({
    secret,
    salt: name,
    maxAge: 300,
    token: { farmAccount, battleNetAccessToken: randomUUID() },
  });
  await context.addCookies([{ name, value, url: base, httpOnly: true }]);
}
const editor = page
  .locator("details")
  .filter({ has: page.locator(">summary", { hasText: /^Rotation ·/ }) })
  .first();
const button = (name) => editor.getByRole("button", { name, exact: true });
const profile = editor.getByRole("combobox", { name: "Profile", exact: true });
const title = editor.getByRole("textbox", { name: "Profile name" });
const options = profile.locator("option");
async function open(picker) {
  await page.goto(base + "/dev/rotation-fixture?picker=" + picker + "&lang=en");
  await editor.locator("summary").first().click();
  await title.waitFor();
}
async function submit(label) {
  const response = page.waitForResponse((r) =>
    r.url().endsWith("/gear-profiles"),
  );
  await button(label).click();
  const reply = await response;
  assert.equal(reply.status(), 200);
  assert.match(reply.headers()["cache-control"], /private, no-store/);
  return (await reply.json()).profiles;
}
mkdirSync(dir);
try {
  copyFileSync(
    new URL("./retail-combat-fixture.tsx.txt", import.meta.url),
    file,
  );
  await page.addInitScript(() =>
    localStorage.setItem("gildra-consent", "declined"),
  );
  await page.route("**/api/wow/**", (r) =>
    r.request().url().endsWith("/gear-profiles") ? r.continue() : r.abort(),
  );
  await session(account);
  await open("farm");
  await button("Priorities").click();
  await editor
    .getByRole("button", { name: / down$/ })
    .first()
    .click();
  await editor.getByText("When ready", { exact: true }).first().click();
  await button("Add condition").click();
  await button("Add condition").click();
  await editor
    .getByRole("combobox", { name: "Condition", exact: true })
    .last()
    .selectOption("targets");
  await button("Move condition up").last().click();
  await title.fill("Fury");
  const [saved] = await submit("Save");
  assert.equal(saved.combatPolicy.mode, "priority");
  assert.deepEqual(
    saved.combatPolicy.rules[0].conditions.map((c) => c.kind),
    ["targets", "rage"],
  );
  assert.ok(saved.encounter.fightLengthSeconds);
  const copies = await submit("Duplicate");
  assert.equal(copies.length, 2);
  assert.deepEqual(copies[1].combatPolicy, saved.combatPolicy);
  await title.fill("Renamed");
  assert.equal((await submit("Save"))[1].name, "Renamed");
  await session(randomUUID());
  await open("auction");
  assert.equal(await options.count(), 1);
  await session(account);
  await open("auction");
  assert.equal(await options.count(), 3);
  await profile.selectOption({ label: "Fury" });
  assert.equal(await button("Priorities").getAttribute("aria-pressed"), "true");
  assert.deepEqual((await submit("Save"))[0], saved);
  page.on("dialog", (d) => d.accept());
  assert.equal((await submit("Delete")).length, 1);
  await profile.selectOption({ label: "Renamed" });
  assert.deepEqual(await submit("Delete"), []);
  await open("farm");
  assert.equal(await options.count(), 1);
  console.log(
    "PASS Auth.js test session, two accounts, renewed token, Farm ↔ Auction, CRUD",
  );
} finally {
  await browser.close();
  unlinkSync(file);
  rmdirSync(dir);
}
