import test from "node:test";
import assert from "node:assert/strict";
import { catalogLoadoutItem, normalizeGearCandidate } from "../../../lib/wow/gearCandidates.ts";
import { validateGearLoadout } from "../../../lib/wow/gearCompatibility.ts";
import { record, context } from "../reliability/market-harness.mjs";

function item(id, category = 341, build = "12.1.0.69587") {
  const entity = record(id);
  entity.payload.LimitCategory = category;
  entity.tooltip.blocks.push({ type: "provenance", build });
  return entity;
}
test("a verified base category permits three crafted pieces on both equipped and purchased paths", () => {
  const gear = ["HEAD", "CHEST", "WRIST", "HANDS"].map((slot, i) => {
    const entity = item(100 + i);
    entity.tooltip.blocks[0].inventory_type = [1, 5, 9, 10][i];
    const worn = catalogLoadoutItem(entity, slot);
    assert.equal(worn.limitQuantity, 3);
    assert.equal(normalizeGearCandidate(entity, context(slot)).constraints.limitQuantity, 3);
    return worn;
  });
  validateGearLoadout(gear.slice(0, 3), 72);
  assert.throws(() => validateGearLoadout(gear, 72), /unique_equipped_conflict/);
});
test("unsupported, missing or contradictory provenance cannot relax a limit", () => {
  const cap = (e) => catalogLoadoutItem(e, "WRIST").limitQuantity;
  assert.equal(cap(item(1, 341, "12.1.5.70783")), 3);
  assert.equal(cap(item(1, 341, "")), undefined);
  assert.equal(cap(item(1, 341, "12.2.0.70783")), undefined);
  assert.equal(cap(item(1, 999999)), undefined);
  const e = item(1);
  e.tooltip.blocks[1].build_number = 70783;
  assert.equal(cap(e), undefined);
  e.tooltip.blocks[1].build_number = 69587;
  e.payload.LimitCategoryQuantity = 1;
  assert.equal(cap(e), 1);
});
