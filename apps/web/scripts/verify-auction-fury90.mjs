// Equipment-only receipts for the archived Horde Slayer. Rebuild legal offers
// from pinned metadata and raw auction rows, never trust caller-supplied gear.
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { budget } from "./replay-auction-fury81.mjs";
import { input } from "./replay-auction-fury90.mjs";
import { load } from "./select-auction-fury90.mjs";
import { receiptChecker } from "./replay-auction-receipt.mjs";
import { auctionGearSlots } from "../lib/wow/auctionGearSelection.ts";
import { auctionVariantKey } from "../lib/wow/auctionItemVariant.ts";
import { resolveEquipment, validateGearLoadout } from "../lib/wow/gearCompatibility.ts";
import { setState, trialLots } from "../lib/wow/auctionEquipmentTrial.ts";
import rules from "../tests/auction/completion/fixtures/role-equipment-m57.json" with { type: "json" };

const active = (gear) => setState(gear, input.specId, rules.spells, new Set([60]));

export function checker(intake, market, prices) {
  const { snapshot, realm, base, candidates } = intake;
  const variants = new Map(candidates.map((c) => [c.key, c]));
  const offers = new Map(market.offers.map((o) => [o.auctionId, o]));
  assert.equal(variants.size, candidates.length);
  assert.equal(offers.size, market.offers.length);
  const check = receiptChecker(market.offers, prices);
  validateGearLoadout(base, input.specId);
  const before = active(base);
  assert.equal(before.pending.size, 0);
  return (row) => {
    assert.equal(row.snapshot, snapshot);
    assert.equal(row.realm, realm);
    const { cost, parts } = row;
    assert.ok(Array.isArray(parts) && parts.length <= 16);
    assert.ok(!row.consumable && !row.enhancement && !row.consumables, "expected equipment only");
    assert.ok(Number.isSafeInteger(cost) && cost >= 0 && cost <= budget, "invalid cost");
    const purchases = [], changes = [], levels = [];
    for (const part of parts) {
      assert.ok(Array.isArray(part) && part.length === 4, "expected slot, key, auction ID and copper");
      const [slotType, variantKey, auctionId, lotCostCopper] = part;
      const v = variants.get(variantKey), offer = offers.get(auctionId);
      assert.ok(v && offer && v.slots.includes(slotType), "inadmissible item or slot");
      assert.equal(offer.quantity, 1);
      assert.equal(auctionVariantKey(offer), variantKey);
      assert.equal(trialLots(v.change, [offer], budget).lots.length, 1, "raw variant changed");
      assert.ok(v.lots.some(([a,c,q]) => a === auctionId && c === lotCostCopper && q === 1), "wrong lot or price");
      const itemId = v.change.itemId;
      assert.equal(v.equip.itemId, itemId);
      changes.push({ ...v.equip, slotType });
      purchases.push({ slotType, variantKey, auctionId, lotCostCopper, itemId, quantity: 1 });
      levels.push(v.level);
    }
    assert.equal(new Set(purchases.map((p) => p.slotType)).size, parts.length, "duplicate slot");
    assert.equal(new Set(purchases.map((p) => p.auctionId)).size, parts.length, "lot reused");
    const { final, removesEquipped } = resolveEquipment(base, changes, input.specId, auctionGearSlots);
    assert.ok(!removesEquipped && final.length === 16 && changes.every((c) => final.includes(c)));
    validateGearLoadout(final, input.specId);
    const result = { purchases, totalCopper: cost, itemsCopper: cost };
    assert.ok(check({ result, budgetCopper: budget }).exact, "stale price or stock");
    const after = active(final);
    return {
      snapshot, realm, cost, levels,
      lost: [...before.active].filter((id) => !after.active.has(id)),
      gained: [...after.active].filter((id) => !before.active.has(id)),
      unverifiedSets: [...after.pending],
    };
  };
}

export function checkReceipt(intake, market, prices, row) {
  return checker(intake, market, prices)(row);
}

export function coverage(row, verify) {
  const slots = new Set();
  let checks = 0, m69 = 0, effects = 0, weaponGap = 0, higher = 0, max = 0;
  verify({ snapshot: row.snapshot, realm: row.realm, cost: 0, parts: [] });
  for (const c of row.candidates) {
    max = Math.max(max, c.level);
    if (c.m69) m69 += c.lots.length;
    if (c.effects) effects += c.lots.length;
    if (c.weaponGap) weaponGap += c.lots.length;
    if (c.slots.some((s) => c.level > row.base.find((b) => b.slotType === s).level)) higher += c.lots.length;
    for (const slot of c.slots) {
      slots.add(slot);
      for (const [id,cost] of c.lots) verify({
        snapshot: row.snapshot, realm: row.realm, cost, parts: [[slot,c.key,id,cost]],
      });
      checks++;
    }
  }
  return { snapshot:row.snapshot, realm:row.realm, total:row.total, ...row.counts, slots:slots.size,
           keys:row.candidates.length, checks, m69, effects, weaponGap, higher, max };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [folder, source] = process.argv.slice(2);
  assert.ok(folder && source, "expected market folder and either receipts.jsonl or --coverage");
  const lines = source === "--coverage" ? null : readFileSync(source,"utf8").trim().split(/\r?\n/);
  const inputs = lines?.map((line, index) => ({ index, row:JSON.parse(line), receipt:hash("sha256",line) }));
  const results = [];
  for (const { source: market, row } of load(folder)) {
    const verify = checker(row, market, market.prices);
    if (!inputs) results.push(coverage(row, verify));
    else for (const { index, row: candidate, receipt } of inputs) {
      if (candidate.snapshot !== row.snapshot || candidate.realm !== row.realm) continue;
      assert.ok(!results[index], "ambiguous snapshot");
      results[index] = { index, receipt, ...verify(candidate) };
    }
  }
  if (inputs) for (const { index } of inputs) assert.ok(results[index], "unknown snapshot or realm");
  for (const result of results) console.log(JSON.stringify(result));
}
