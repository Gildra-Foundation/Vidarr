// Disposable release checkout only. Synthetic Auth.js account, public character,
// local HTTP handlers, worker, profile storage and real Chromium interactions.
import { chromium } from "playwright-core";
import { encode } from "next-auth/jwt";
import assert from "node:assert/strict";
import {
  existsSync,
  readFileSync,
  writeFileSync,
  mkdtempSync,
  mkdirSync,
  rmSync,
  rmdirSync,
  unlinkSync,
} from "node:fs";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { randomUUID } from "node:crypto";
const secret = randomUUID(),
  battleNetAccessToken = randomUUID();
const base = "http://127.0.0.1:3281";
const fixture = "rotation-" + randomUUID();
const ru = process.argv.includes("--ru");
const lang = ru ? "ru" : "en";
const path = "/dev/" + fixture + "?picker=farm&lang=" + lang;
async function exercise() {
  const browser = await chromium.launch();
  const context = await browser.newContext({
    viewport: { width: ru ? 390 : 1440, height: 940 },
    hasTouch: ru,
  });
  const page = await context.newPage();
  const account = randomUUID();
  const name = "authjs.session-token";
  const value = await encode({
    secret,
    salt: name,
    maxAge: 600,
    token: { farmAccount: account, battleNetAccessToken },
  });
  await context.addCookies([{ name, value, url: base, httpOnly: true }]);
  page.setDefaultTimeout(25000);
  const errors = [];
  page.on("pageerror", (err) => errors.push(err.message));
  page.on("response", async (r) => {
    const path = new URL(r.url()).pathname;
    if (!path.startsWith("/api/wow")) return;
    const body = await r.json().catch(() => ({}));
    if (
      r.request().method() === "POST" ||
      body?.error ||
      body?.status === "completed"
    )
      console.log(
        "api",
        path,
        r.status(),
        body?.error,
        body?.status,
        body?.result?.baselineDps,
      );
  });
  const editor = page
    .locator("details")
    .filter({
      has: page.locator(">summary", {
        hasText: ru ? /^Ротация ·/ : /^Rotation ·/,
      }),
    })
    .first();
  const panel = page.locator("[data-combat-comparison]");
  const btn = (parent, name) =>
    parent.getByRole("button", { name, exact: typeof name === "string" });
  async function run(policy) {
    const submit = btn(page, ru ? "Проверить добычу" : "Check the loot");
    const completed = page.waitForResponse(
      async (r) => {
        if (
          !r.url().includes("/api/wow/gear-farm-plans") ||
          r.request().method() !== "GET"
        )
          return false;
        const data = await r.json().catch(() => null);
        return (
          data?.status === "completed" &&
          data.result?.settings?.combatPolicy?.mode === policy
        );
      },
      { timeout: 150000 },
    );
    const started = page.waitForRequest(
      (r) => r.method() === "POST" && r.url().includes("gear-farm-plans"),
    );
    await submit.click();
    const body = (await started).postDataJSON();
    console.log(
      "submitted",
      body.fightLengthSeconds,
      body.combatPolicy?.mode,
      body.selectedSlots,
    );
    assert.equal(body.combatPolicy?.mode, policy);
    assert.equal(body.fightLengthSeconds, 60);
    assert.deepEqual(body.selectedSlots, ["HEAD"]);
    if (!(await panel.evaluate((e) => e.open)))
      await panel.locator("summary").first().click();
    await Promise.race([
      btn(panel, ru ? /Закрепить результат/ : /Pin result/).waitFor({
        timeout: 150000,
      }),
      page
        .locator("[data-gear-farm] [role=alert]")
        .first()
        .waitFor({ timeout: 150000 })
        .then(() => {
          throw Error("search failed");
        }),
    ]);
    const { result } = await (await completed).json();
    assert.ok(result.engine.startsWith("SimulationCraft"));
    assert.ok(
      result.coverage.exactVariants > 0 && result.coverage.simulations >= 2,
    );
    assert.ok(result.replayId);
    assert.equal(result.settings.fightLengthSeconds, 60);
    if (policy)
      assert.deepEqual(
        result.settings.combatPolicy.rules.map((r) => r.ability),
        ["bloodthirst", "raging-blow"],
      );
    console.log(
      await btn(panel, ru ? /Закрепить результат/ : /Pin result/).innerText(),
    );
    await btn(panel, ru ? /Закрепить результат/ : /Pin result/).click();
  }
  try {
    await page.addInitScript(() =>
      localStorage.setItem("gildra-consent", "declined"),
    );
    await page.goto(base + path);
    // A profile saved before the character switched away from Avatar.
    const prior = await context.request.post(base + "/api/wow/gear-profiles", {
      data: {
        action: "save", name: "Old talents", revision: "",
        character: "eu--eversong--элкардия", edition: "retail", spec: "fury-warrior",
        encounter: { scenario: "single-target", targets: 1, fightLengthSeconds: 60 },
        combatPolicy: {
          version: 1, edition: "retail", spec: "fury-warrior", mode: "set",
          trinkets: false, consumables: false, buffs: [],
          rules: [{ ability: "avatar", conditions: [] }],
        },
      },
    });
    assert.equal(prior.status(), 200);
    await editor.locator("summary").first().click();
    await editor
      .getByRole("textbox", { name: ru ? "Название профиля" : "Profile name" })
      .waitFor();
    await page.locator('[data-upgrade-slot="HEAD"] label').first().click();
    const profiles = editor.getByRole("combobox", {
      name: ru ? "Профиль" : "Profile", exact: true,
    });
    await profiles.selectOption({ label: "Old talents" });
    await editor.getByRole("alert").waitFor();
    assert.equal(await btn(page, ru ? "Проверить добычу" : "Check the loot").isDisabled(), true);
    assert.equal(await btn(editor, ru ? "Сохранить" : "Save").isDisabled(), true);
    const stale = editor.locator('[data-ability="avatar"]');
    assert.match(await stale.innerText(), ru ? /нет таланта/ : /talent unavailable/);
    await btn(editor, ru ? "Кровожадность" : "Bloodthirst").click();
    await btn(stale, ru ? /^Убрать / : /^Remove /).click();
    assert.equal(await editor.getByRole("alert").count(), 0);
    await btn(editor, ru ? "Стандартная" : "Default").click();
    await profiles.selectOption({ label: ru ? "Новый профиль" : "New profile" });
    const duration = page.getByRole("spinbutton", {
      name: ru ? "Длительность, с" : "Duration, seconds",
    });
    await duration.fill("60");
    await duration.press("Tab");
    await run(undefined);
    await btn(editor, ru ? "Приоритеты" : "Priorities").click();

    assert.equal(await stale.count(), 0);
    for (const ability of await editor
      .locator("li[data-ability]")
      .evaluateAll((rows) => rows.map((row) => row.dataset.ability))) {
      if (!["bloodthirst", "raging-blow"].includes(ability))
        await btn(
          editor.locator('[data-ability="' + ability + '"]'),
          ru ? /^Убрать / : /^Remove /,
        ).click();
    }
    await editor
      .getByRole("textbox", { name: ru ? "Название профиля" : "Profile name" })
      .fill("QA Fury");
    await btn(editor, ru ? "Сохранить" : "Save").click();
    await editor
      .getByText(ru ? "Сохранено" : "Saved", { exact: true })
      .waitFor();
    await btn(editor, ru ? "Стандартная" : "Default").click();
    await editor
      .getByRole("combobox", { name: ru ? "Профиль" : "Profile", exact: true })
      .selectOption({ label: ru ? "Новый профиль" : "New profile" });
    await editor
      .getByRole("combobox", { name: ru ? "Профиль" : "Profile", exact: true })
      .selectOption({ label: "QA Fury" });
    await run("priority");
    const panelText = await panel.innerText();
    assert.match(panelText, ru ? /Голова ·/ : /Head ·/);
    assert.doesNotMatch(panelText, /HEAD ·/);
    assert.match(panelText, /95%/);
    const result = page.waitForResponse(
      (r) => r.url().endsWith("/gear-replay"),
      { timeout: 120000 },
    );
    await btn(
      panel,
      ru
        ? "Проверить оба комплекта с обеими ротациями"
        : "Test both sets with both rotations",
    ).click();
    const response = await result;
    assert.equal(response.status(), 200);
    const matrix = await response.json();
    assert.equal(matrix.iterations, 750);
    assert.notDeepEqual(matrix.rows[0].dps, matrix.rows[1].dps);
    await panel
      .getByText(ru ? /750 боёв на комплект/ : /750 fights per set/)
      .waitFor();
    console.log("cross", JSON.stringify(matrix));
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 940 });
      await panel.locator("[data-cross-result]").scrollIntoViewIfNeeded();
      await page.waitForTimeout(500);
      assert.ok(
        await panel.evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
      );
      if (process.env.QA_ARTIFACTS)
        await page.screenshot({
          path: join(
            process.env.QA_ARTIFACTS,
            "rot-browser-" + lang + "-" + width + ".png",
          ),
        });
      console.log(
        "width",
        width,
        await panel.evaluate((el) => [
          el.clientWidth,
          el.scrollWidth,
          document.documentElement.scrollWidth,
        ]),
      );
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      );
    }
    assert.deepEqual(errors, []);
    console.log("PASS");
  } catch (e) {
    console.log(
      "alerts",
      await page.locator("[role=alert]").allInnerTexts(),
      "errors",
      errors,
    );
    if (process.env.QA_ARTIFACTS)
      await page.screenshot({
        path: join(process.env.QA_ARTIFACTS, "rot-e2e-fail.png"),
      });
    throw e;
  } finally {
    await browser.close();
  }
}
async function launch() {
  assert.ok(
    !existsSync("../../.git"),
    "Run in a disposable git archive from apps/web",
  );
  const worker = new URL(process.env.ROTATION_WORKER_URL);
  assert.equal(worker.hostname, "127.0.0.1");
  assert.ok(
    process.env.API_INTERNAL_URL && existsSync(process.env.GILDRA_GEAR_WASM),
  );
  const { BATTLENET_CLIENT_ID: id, BATTLENET_CLIENT_SECRET: key } = process.env;
  assert.ok(id && key);
  const auth = await fetch("https://oauth.battle.net/token", {
    method: "POST",
    redirect: "error",
    signal: AbortSignal.timeout(15000),
    headers: {
      Authorization: "Basic " + Buffer.from(id + ":" + key).toString("base64"),
      "Content-Type": "application/x-www-form-urlencoded",
    },
    body: "grant_type=client_credentials",
  });
  assert.equal(auth.status, 200);
  const app = (await auth.json()).access_token;
  assert.ok(app);
  const dir = join("app/(site)/dev", fixture);
  const pageFile = join(dir, "page.tsx");
  const template = readFileSync(
    "scripts/retail-combat-fixture.tsx.txt",
    "utf8",
  );
  mkdirSync(dir);
  const state = mkdtempSync(join(tmpdir(), "gildra-e2e-"));
  let server;
  try {
    writeFileSync(
      pageFile,
      template.replace("gear:[]", 'unavailableRotationButtons:["avatar"],gear:[]').replace(
        'characterSlug:"fixture"',
        'characterSlug:"eu--eversong--элкардия"',
      ),
    );
    const env = {
      PATH: process.env.PATH,
      HOME: process.env.HOME,
      AUTH_SECRET: secret,
      AUTH_TRUST_HOST: "true",
      GILDRA_AUCTION_STATE_DIR: state,
      SITE_PUBLIC_ORIGIN: base,
      GILDRA_STAGING: "1",
      CHARACTER_UPGRADES_ENABLED: "true",
      NEXT_TELEMETRY_DISABLED: "1",
      NEXT_PRIVATE_DISABLE_DEV_OVERLAY_UX: "1",
      API_INTERNAL_URL: process.env.API_INTERNAL_URL,
      ROTATION_WORKER_URL: worker.href,
      GILDRA_GEAR_WASM: resolve(process.env.GILDRA_GEAR_WASM),
      QA_APP: app,
      QA_ROSTER: battleNetAccessToken,
      NODE_OPTIONS:
        "--require=" +
        JSON.stringify(resolve("scripts/qa-rotation-roster.cjs")),
    };
    server = spawn(
      process.execPath,
      [
        "../../node_modules/next/dist/bin/next",
        "dev",
        "-H",
        "127.0.0.1",
        "-p",
        "3281",
      ],
      { env, stdio: "ignore" },
    );
    for (let i = 0; i < 60; i++) {
      assert.equal(server.exitCode, null, "Isolated Next dev stopped");
      const ready = await fetch(base + path, {
        redirect: "error",
        signal: AbortSignal.timeout(30000),
      }).catch(() => null);
      if (ready) {
        await ready.body?.cancel();
        assert.equal(ready.status, 200);
        return await exercise();
      }
      await delay(500);
    }
    throw Error("Next dev startup timeout");
  } finally {
    if (server?.pid && server.exitCode === null && !server.signalCode) {
      const ended = once(server, "exit");
      server.kill("SIGTERM");
      await ended;
    }
    if (existsSync(pageFile)) unlinkSync(pageFile);
    rmdirSync(dir);
    rmSync(state, { recursive: true, force: true });
  }
}
await launch();
