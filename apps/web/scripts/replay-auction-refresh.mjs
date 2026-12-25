import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { pathToFileURL } from "node:url";
import {
  createAuctionGearMechanicalCache,
  auctionGearMechanicalKey,
} from "../lib/wow/auctionGearMechanicalCache.ts";
import { readMarket } from "./replay-auction-region.mjs";
import { coldModel, hybrid, stage } from "./replay-auction-cold.mjs";

// Exact physical keys only. Rebuild discovery and every receipt from the
// new market. Nothing from the old market can add an option to the plan.
export function physicalKey(input) {
  const { spec, talents, specializations, equipment, variants } = input;
  const fingerprint = hash(
    "sha256",
    JSON.stringify(["Replay", 90, 1, 1, spec, talents, specializations, equipment]),
  );
  const changes = new Map(variants.map((v) => [v.key, v.change]));
  const neck = equipment.equipped_items.find((i) => i.slot.type === "NECK").item.id;
  return (k, iterations) => {
    const [variant, gemId] = k.split("/");
    const gem = Number(gemId);
    const request = { spec, scenario: "single-target", fightLengthSeconds: 120, targets: 1 };
    if (iterations !== 100) request.precision = "finalist";
    if (variant === "empty") {
      assert.equal(gem, 0);
      request.removedSlots = ["NECK"];
    } else if (variant === "equipped") {
      if (gem) request.ownedChanges = [{ slotType: "NECK", itemId: neck, gems: [{ index: 0, itemId: gem }] }];
    } else {
      assert.ok(changes.has(variant));
      request.gearChanges = [{ ...changes.get(variant), ...(gem ? { gemIds: [gem] } : {}) }];
    }
    return (iterations === 2000 ? "confirm2000:" : "") + auctionGearMechanicalKey(fingerprint, request);
  };
}
function stages(model, h) {
  const keys = Object.keys(h.confirm.scores);
  return [new Map([...h.probes, ...h.retries]), h.short, stage(model, "guardconfirm", keys, false).scores];
}
export function replayRefresh(previous, region, model, h) {
  const oldRegion = readMarket(previous);
  const old = coldModel(oldRegion, false, previous);
  const before = stages(old, hybrid(oldRegion, old, false, true));
  const after = stages(model, h);
  let time = Date.parse(oldRegion.manifest.files[0].sourceUpdatedAt);
  const cache = createAuctionGearMechanicalCache(() => time);
  const owner = "replay",
    first = cache.scoped(owner);
  const oldKey = physicalKey(old.input),
    key = physicalKey(model.input);
  for (const scores of before) for (const [id, m] of scores) first.set(oldKey(id, m.iterations), m);
  const elapsed = Date.parse(region.manifest.files[0].sourceUpdatedAt) - time;
  assert.ok(elapsed > 0);
  time += elapsed;
  const next = cache.scoped(owner),
    other = cache.scoped("other");
  const lookupStart = performance.now();
  const stagesResult = after.map((scores, i) => {
    let hits = 0;
    for (const [id, m] of scores) {
      const digest = key(id, m.iterations);
      assert.equal(other.get(digest, m.engine, m.iterations), undefined);
      const found = next.get(digest, m.engine, m.iterations);
      if (!found) continue;
      assert.deepEqual(found, m, id);
      hits++;
    }
    return { before: before[i].size, requested: scores.size, hits };
  });
  return { elapsed, lookupMs: performance.now() - lookupStart, stages: stagesResult };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const region = readMarket(),
    model = coldModel(region, true),
    h = hybrid(region, model, false, true);
  console.log(replayRefresh(process.argv[2], region, model, h));
}
