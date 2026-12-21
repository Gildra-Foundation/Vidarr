// Public Battle.net QA witness. No account login, inventory, personal token or shared jobs.
import assert from "node:assert/strict";
import { createHash, randomUUID } from "node:crypto";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { getBattleNetSimulationSnapshot } from "../lib/wow/battleNetCharacterDetails.ts";
import { requestedFarmRules } from "../lib/wow/gearFarm/rules.ts";
import { runGearFarmFromSnapshot } from "../lib/wow/gearFarm/runner.ts";
import { getAuctionGearSearch } from "../lib/wow/auctionGearSearchStore.ts";
import {
  assembleAuctionGearSearch,
  continueAuctionGearSearch,
  startAuctionGearSearchFromSnapshot,
  verifyAuctionGearSearch,
} from "../lib/wow/auctionGearRunner.ts";
import {
  readReplays,
  replayRotations,
} from "../lib/wow/gear/rotationReplay.ts";
import { parseCombatPolicy } from "../lib/wow/gear/combatPolicy.ts";
const mode = process.argv[2] ?? "loot";
assert.ok(["loot", "auction", "combined"].includes(mode));
const enhance = process.argv.includes("--enhanced");
const raid = process.argv.includes("--raid");
const locale = process.argv.includes("--ru") ? "ru" : "en";
const fullMarket = process.argv.includes("--full-market");
const worker = new URL(process.env.ROTATION_WORKER_URL);
assert.ok(["localhost", "127.0.0.1"].includes(worker.hostname));
const signal = AbortSignal.timeout(600000);
const credentials = Buffer.from(
  process.env.BATTLENET_CLIENT_ID + ":" + process.env.BATTLENET_CLIENT_SECRET,
).toString("base64");
const auth = await fetch("https://oauth.battle.net/token", {
  method: "POST",
  signal,
  headers: {
    Authorization: "Basic " + credentials,
    "Content-Type": "application/x-www-form-urlencoded",
  },
  body: "grant_type=client_credentials",
});
assert.equal(auth.status, 200);
const token = (await auth.json()).access_token;
const owner = createHash("sha256")
  .update("battle-net:" + token)
  .digest("hex");
const realm = raid ? process.env.QA_PUBLIC_REALM : "eversong";
const name = raid ? process.env.QA_PUBLIC_FURY?.toLowerCase() : "элкардия";
assert.ok(realm && name);
const response = await fetch(
  "https://eu.api.blizzard.com/profile/wow/character/" +
    encodeURIComponent(realm) +
    "/" +
    encodeURIComponent(name) +
    "?namespace=profile-eu&locale=en_GB",
  { signal, headers: { Authorization: "Bearer " + token } },
);
assert.equal(response.status, 200);
const p = await response.json();
const character = {
  id: p.id,
  name: p.name,
  level: p.level,
  realm: p.realm,
  playableClass: p.character_class,
  playableRace: p.race,
  faction: p.faction,
  region: "eu",
  accountId: 0,
  armoryUrl: "",
};
const armory = await getBattleNetSimulationSnapshot(token, character, signal, {
  professions: mode === "auction",
});
assert.equal(armory.activeSpecializationId, 72);
const custom = parseCombatPolicy(
  {
    version: 1,
    edition: "retail",
    mode: "priority",
    spec: "fury-warrior",
    trinkets: false,
    consumables: false,
    buffs: [],
    rules: ["bloodthirst", "raging-blow"].map((ability) => ({
      ability,
      conditions: [],
    })),
  },
  "retail",
);
const temp = mkdtempSync(join(tmpdir(), "live-rotation-"));
process.env.GILDRA_AUCTION_STATE_DIR = temp;
process.env.AUTH_SECRET = randomUUID();
const original = globalThis.fetch;
let policy;
const calls = [];
globalThis.fetch = async (input, init) => {
  const url = new URL(
    typeof input === "string" || input instanceof URL
      ? String(input)
      : input.url,
  );
  if (
    url.origin === worker.origin &&
    url.pathname.startsWith("/v1/wow/rotation/simulations")
  ) {
    const payload = JSON.parse(init.body);
    const base = payload.base ?? payload;
    calls.push({
      scenario: base.scenario,
      mode: base.actionListMode,
      policy: base.combatPolicy,
      seconds: base.fightLengthSeconds,
      targets: base.targets,
      precision: base.precision,
    });
  }
  const reply = await original(input, init);
  if (reply.status >= 400 && url.origin !== worker.origin)
    console.log(
      "external",
      url.pathname.split("/").slice(1, 4).join("/"),
      reply.status,
    );
  if (!reply.ok && url.origin === worker.origin)
    console.log("worker", url.pathname, reply.status);
  return reply;
};
let previous = "";
const progress = ({ phase }) => {
  if (phase !== previous) {
    console.log(mode, phase);
    previous = phase;
  }
};
const common = {
  characterSlug: ["eu", realm, name].join("--"),
  locale,
  scenario: "single-target",
  fightLengthSeconds: 60,
  targets: 1,
  objective: "dps",
};
async function search() {
  const input = { ...common, combatPolicy: policy };
  if (mode !== "auction") {
    const result = await runGearFarmFromSnapshot(
      {
        ...input,
        sources: mode,
        ...(enhance ? { enhancementMode: "enhanced" } : {}),
        ...(raid
          ? {
              raidDifficulty: "mythic",
              excludedSources: requestedFarmRules()
                .filter((r) => r.slug !== "venomous-abyss")
                .map((r) => r.slug),
            }
          : {}),
        ...(mode === "combined"
          ? { budgetGold: 10000, selectedSlots: ["HEAD"] }
          : {}),
      },
      character,
      armory,
      token,
      signal,
      progress,
      undefined,
      owner,
    );
    console.log(
      "farm",
      result.engine,
      result.baselineDps,
      result.plan?.dps,
      result.coverage.simulations,
      result.market?.status,
    );
    console.log(
      "loot items",
      result.coverage.lootItemsChecked,
      "instances",
      result.coverage.instancesChecked,
    );
    console.log(
      "exact variants",
      result.coverage.exactVariants,
      "market measured",
      result.market?.measured,
      "activities",
      result.activities
        .filter((a) => a.lootItemsChecked)
        .map((a) => [
          a.id,
          a.lootSource ?? "catalog",
          a.bosses.length,
          a.targets.length,
          a.variantsUnverified,
        ]),
    );
    if (result.activities.some((a) => a.lootSource))
      assert.equal(result.coverage.searchLimited, true);
    if (enhance)
      console.log(
        "enhancements",
        result.enhancementStatus,
        result.coverage.enhancedSets,
      );
    if (raid) assert.equal(result.activities[0].journalInstanceId, 1320);
    assert.ok(result.coverage.exactVariants > 0);
    if (mode === "loot")
      assert.ok(
        result.coverage.lootItemsChecked > 0,
        "No accessible loot in the published catalog",
      );
    if (mode === "combined") {
      assert.equal(result.market?.status, "available");
      assert.ok(result.market.measured > 0);
    }
    if (enhance) assert.ok(result.coverage.enhancedSets > 0);
    assert.deepEqual(result.settings.combatPolicy, policy);
    return result;
  }
  let result = await startAuctionGearSearchFromSnapshot(
    {
      ...input,
      selectedSlots: ["NECK"],
      enhancementMode: "equipment",
      budgetCopper: 100000000,
    },
    character,
    armory,
    owner,
    token,
    signal,
    progress,
    undefined,
    undefined,
    fullMarket,
  );
  const entry = getAuctionGearSearch(owner, result.searchId);
  for (let turn = 0; !result.searchComplete && turn < 100; turn++) {
    await verifyAuctionGearSearch(entry, token, signal, false);
    result = await continueAuctionGearSearch(
      entry,
      signal,
      progress,
      token,
      undefined,
      fullMarket,
    );
  }
  console.log("offers", result.items.length, result.searchComplete);
  assert.ok(result.items.length && result.searchComplete);
  for (let turn = 0; turn < 100; turn++) {
    await verifyAuctionGearSearch(entry, token, signal, false);
    const assembly = await assembleAuctionGearSearch(
      entry,
      undefined,
      signal,
      progress,
      token,
      undefined,
      fullMarket,
      true,
    );
    if (!assembly.exhaustiveComplete) continue;
    assert.deepEqual(assembly.combatPolicy, policy);
    assert.ok(assembly.spentCopper <= assembly.budgetCopper);
    console.log(
      "auction",
      assembly.engine,
      assembly.comparison.baselineDps,
      assembly.comparison.candidateDps,
      assembly.spentCopper,
    );
    return assembly;
  }
  throw Error("assembly_timeout");
}
// Exercise actual HTTP handlers, client backoff, private jobs and native
// simulation. The harness supplies only test identities and a trusted snapshot.
async function queueCheck() {
  const { burst } = await import("./qa-farm-burst.mjs");
  const { AsyncLocalStorage } = await import("node:async_hooks");
  const context = new AsyncLocalStorage();
  const results = new Map();
  const settings = (i) => ({
    scenario: "single-target",
    fightLengthSeconds: 60,
    targets: 1,
    objective: "dps",
    selectedSlots: ["HEAD"],
    excludedSources: requestedFarmRules()
      .filter((r) => r.slug !== "windrunner-spire")
      .map((r) => r.slug),
    ...(i % 2 ? { combatPolicy: custom } : {}),
  });
  const send = globalThis.fetch;
  globalThis.fetch = async (input, init) => {
    const address = new URL(
      typeof input === "string" || input instanceof URL
        ? String(input)
        : input.url,
    );
    if (
      address.origin === worker.origin &&
      address.pathname.startsWith("/v1/wow/rotation/simulations")
    ) {
      const task = context.getStore();
      assert.ok(task);
      const body = JSON.parse(init.body);
      const base = body.base ?? body;
      assert.deepEqual(base.combatPolicy, settings(task.index).combatPolicy);
      assert.equal(
        base.actionListMode,
        task.index % 2 ? "gear-policy" : "native",
      );
      task.count++;
    }
    return send(input, init);
  };
  try {
    await burst({
      users: 12,
      settings,
      run: async (input, index, jobSignal, progress) => {
        const task = { index, count: 0 };
        assert.deepEqual(input.combatPolicy, settings(index).combatPolicy);
        const result = await context.run(task, () =>
          runGearFarmFromSnapshot(
            input,
            character,
            armory,
            token,
            AbortSignal.any([signal, jobSignal]),
            progress,
            undefined,
            "qa-" + index,
          ),
        );
        assert.ok(
          task.count >= 2 &&
            result.coverage.exactVariants > 0 &&
            result.baselineDps > 0,
        );
        assert.deepEqual(result.settings.combatPolicy, input.combatPolicy);
        const key = index % 2;
        if (results.has(key))
          assert.equal(result.baselineDps, results.get(key));
        results.set(key, result.baselineDps);
        return result;
      },
    });
    assert.equal(results.size, 2);
    assert.notEqual(results.get(0), results.get(1));
    console.log(
      "PASS isolated policy jobs",
      calls.length,
      "native / custom",
      results.get(0),
      results.get(1),
    );
  } finally {
    globalThis.fetch = send;
  }
}
async function paired() {
  const ids = [];
  for (policy of [custom, undefined]) {
    calls.length = 0;
    const start = Date.now();
    const result = await search();
    console.log(
      "simulator calls",
      calls.length,
      "ms",
      Date.now() - start,
      "precisions",
      [...new Set(calls.map((c) => c.precision))],
    );
    assert.ok(calls.some((c) => c.scenario === "single-target"));
    for (const c of calls) {
      assert.deepEqual(c.policy, policy);
      assert.equal(c.mode, policy ? "gear-policy" : "native");
      assert.equal(c.seconds, 60);
      if (mode !== "auction" && c.scenario === "aoe") {
        assert.equal(c.targets, 5);
        assert.equal(c.precision, "auction-finalist");
      } else {
        assert.equal(c.scenario, "single-target");
        assert.equal(c.targets, 1);
      }
    }
    if (fullMarket && mode === "auction")
      assert.ok(calls.some((c) => c.precision === "auction-finalist"));
    assert.ok(result.replayId, "missing receipt");
    ids.push(result.replayId);
  }
  calls.length = 0;
  const matrix = await replayRotations(readReplays(owner, ids), armory, signal);
  assert.equal(calls.length, 4);
  for (const [i, c] of calls.entries()) {
    assert.deepEqual(c.policy, i < 2 ? custom : undefined);
    assert.equal(c.precision, "auction-finalist");
    assert.equal(c.targets, 1);
    assert.equal(c.seconds, 60);
  }
  assert.notDeepEqual(matrix.rows[0].dps, matrix.rows[1].dps);
  console.log("replayed", JSON.stringify(matrix));
}
try {
  if (process.argv.includes("--burst")) await queueCheck();
  else await paired();
} finally {
  globalThis.fetch = original;
  rmSync(temp, { recursive: true, force: true });
}
