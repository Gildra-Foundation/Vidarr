import assert from "node:assert/strict";
import { getFarmSeason, validateFarmManifest } from "../lib/wow/gearFarm/season.ts";
const meta = { game: "modern", environment: "live", wowBuild: "12.1.7.71319", contentHash: "a".repeat(32) };
for (const change of [{game:"classic"}, {environment:"ptr"}, {wowBuild:"12.2.0.10000"}, {contentHash:"../live"}])
  assert.throws(() => validateFarmManifest({...meta,...change}), /farm_rules_update_required/);
const original = globalThis.fetch;
const controller = new AbortController();
let calls = 0, active = false;
try {
  globalThis.fetch = async (url, init) => {
    calls++;
    assert.equal(init.headers, undefined);
    const table = url.split("/").at(-1).split(".")[0];
    assert(url.startsWith("https://www.raidbots.com/static/data/" + (table === "metadata" ? "live" : meta.contentHash) + "/"));
    return Response.json(({metadata:meta, seasons:[{id:37, active}],
      instances:[-32,-1,1317,1320].map(id=>({id, encounters:[{id:1}]})),
      "encounter-items":[{id:251098}], bonuses:{13660:{dropLevelCurve:{curveId:109508}}},
      "bonus-upgrade-sets":Object.fromEntries([615,616,617,618].map(id=>[id,Array(6).fill({})])),
      "item-curves":{109508:{points:[{}]}}})[table]);
  };
  await assert.rejects(getFarmSeason(controller.signal), /farm_rules_update_required/);
  active = true;
  const [first, second] = await Promise.all([getFarmSeason(controller.signal), getFarmSeason(controller.signal)]);
  assert.equal(first,second);
  assert.equal(await getFarmSeason(controller.signal),first);
  assert.equal(calls,14);
  controller.abort();
  await assert.rejects(getFarmSeason(controller.signal), {name:"AbortError"});
} finally { globalThis.fetch = original; }
console.log("PASS season validation, pinned fetch, atomic refresh, retry, cache and abort");
