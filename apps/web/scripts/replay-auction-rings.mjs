import { writeFileSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { archive, readMarket, prepareRegion, prepareReferences } from "./replay-auction-region.mjs";
import { jewelryIds, capture, auditRings, counts, frostMetadata } from "./replay-auction-necklaces.mjs";
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { auctionGearPurchase, auctionPlanCost } from "../lib/wow/auctionGearPlanner.ts";
import { candidateLoadoutItem } from "../lib/wow/gearSimulation.ts";
import { resolveEquipment } from "../lib/wow/gearCompatibility.ts";
import { resolvedAuctionVariant } from "../lib/wow/auctionItemVariant.ts";
import { receiptChecker } from "./replay-auction-receipt.mjs";

const slots = ["FINGER_1", "FINGER_2"];
const worn = [159459, 252258].map((itemId, i) => ({
  slotType: slots[i],
  itemId,
  inventoryType: 11,
  itemSubclassId: 0,
  uniqueEquipped: true,
}));
export function ringReceipts(region, model, realm, gold, specId = 72, equipped = worn) {
  return pairedReceipts(region, model, realm, gold, specId, equipped, slots);
}
export function pairedReceipts(region, model, realm, gold, specId, equipped, slots) {
  const market = region.realms.get(realm),
    cap = gold * 10000;
  const byId = new Map(market.offers.map((o) => [o.auctionId, o]));
  const check = receiptChecker(market.offers, region.prices);
  const options = model.lots
    .filter((l) => l.realm === realm && l.reason === "admitted")
    .flatMap((l) => {
      const o = byId.get(l.auction);
      if (o.buyoutCopper > cap) return [];
      const variant = resolvedAuctionVariant(o, model.variants.get(l.key), "SimulationCraft 1210-01 · 18428cd");
      return [
        {
          auctionId: o.auctionId,
          variantKey: l.key,
          costCopper: o.buyoutCopper,
          quantity: o.quantity,
          candidate: { ...model.candidates.get(l.key), variants: [variant] },
        },
      ];
    });
  const rows = new Map();
  let physical = 0,
    conflicts = 0;
  for (const left of [null, ...options])
    for (const right of [null, ...options]) {
      if (!left && !right) continue;
      const same = left && right && left.auctionId === right.auctionId;
      if (same && left.quantity < 2) continue;
      const cost = (left?.costCopper ?? 0) + (same ? 0 : (right?.costCopper ?? 0));
      if (cost > cap) continue;
      const changes = [left, right].flatMap((o, i) =>
        o ? [{ ...o, candidate: { ...o.candidate, slotType: slots[i] } }] : [],
      );
      const gear = changes.map((o) => candidateLoadoutItem(o.candidate));
      // Independent pair oracle requires no item or category overlap with retained gear.
      assert.ok(
        gear.every((g) => !g.limitCategoryId || !equipped.some((w) => w.limitCategoryId === g.limitCategoryId)),
      );
      assert.ok(gear.every((g) => !equipped.some((w) => w.itemId === g.itemId)));
      const conflict =
        gear.length === 2 &&
        ((gear[0].itemId === gear[1].itemId && gear.some((g) => g.uniqueEquipped)) ||
          (gear[0].limitCategoryId &&
            gear[0].limitCategoryId === gear[1].limitCategoryId &&
            gear.some((g) => g.limitQuantity === 1)));
      try {
        resolveEquipment(equipped, gear, specId, slots);
        assert.ok(!conflict);
      } catch (e) {
        if (e.message !== "unique_equipped_conflict") throw e;
        assert.ok(conflict);
        conflicts++;
        continue;
      }
      assert.equal(auctionPlanCost(changes), cost);
      const result = { purchases: changes.map(auctionGearPurchase), itemsCopper: cost, totalCopper: cost };
      assert.ok(check({ budgetCopper: cost, result }).exact);
      assert.throws(() => check({ budgetCopper: cost - 1, result }), /invalid_receipt/);
      physical++;
      const keys = [left?.variantKey ?? "", right?.variantKey ?? ""],
        key = keys.join("+");
      const prior = rows.get(key);
      if (!prior || prior.cost > cost)
        rows.set(key, { key, keys, cost, auctions: changes.map((o) => o.auctionId) });
    }
  return { realm, gold, offers: options, options: options.length, physical, conflicts, rows: [...rows.values()] };
}
export function ringPlan(region, dir, catalogDir = archive) {
  const model = auditRings(region, dir, catalogDir);
  const markets = [...region.realms.keys()].map((realm) =>
    ringReceipts(region, model, realm, [3693, 1151].includes(realm) ? 1000 : 100),
  );
  const pairs = [...new Set(markets.flatMap((m) => m.rows.map((r) => r.key)))].sort();
  const keys = new Set(pairs.flatMap((k) => k.split("+")));
  const variants = model.input.variants
    .filter((v) => keys.has(v.key))
    .map((v) => ({ ...v, level: model.variants.get(v.key).itemLevel }));
  const data = { source: model.input.sha256, worn, variants, pairs };
  return { markets, counts: counts(model.lots), input: { ...data, sha256: hash("sha256", JSON.stringify(data)) } };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const region = readMarket(),
    ids = jewelryIds(region, archive, 11);
  const dir = process.env.GILDRA_REGION_REPLAY;
  const save = (name, data) =>
    writeFileSync(join(dir, name + ".input.json"), JSON.stringify(data), { mode: 0o600 });
  if (process.argv[2] === "audit") {
    const { markets, counts, input } = ringPlan(region, dir);
    console.log(counts, input.variants.length, input.pairs.length);
    console.table(markets.map(({ rows, offers, ...m }) => ({ ...m, configs: rows.length })));
    save("pairs", input);
  } else {
    assert.ok(["capture", "prepare"].includes(process.argv[2]));
    if (process.argv[2] === "capture") await capture(dir, region, ids, "ring");
    const refs = JSON.parse(readFileSync(join(dir, "ring.references.json")));
    const variants = prepareRegion(region, ids, "finger1"),
      references = prepareReferences(refs, "finger1");
    save("ring", variants);
    save("ringrefs", references);
    save("frost-ring", frostMetadata(variants));
    save("frost-ringrefs", frostMetadata(references));
    if (process.env.VIDARR_GILDRA_DEV === "1") process.exit(0);
  }
}
