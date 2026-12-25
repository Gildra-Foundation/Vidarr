import assert from "node:assert/strict";
import { test } from "node:test";
import { context, offer, record } from "../reliability/market-harness.mjs";
import { discoverySlotNormalizer, variantEntity } from "../../../lib/wow/auctionGearDiscovery.ts";
import { auctionGearSlots } from "../../../lib/wow/auctionGearSelection.ts";
import { normalizeGearCandidate } from "../../../lib/wow/gearCandidates.ts";
import { auctionSummarySlotMatch } from "../../../lib/wow/gearCompatibility.ts";

test("routing is scoped to the requested slot order and retains unknown inventory and specialization checks", () => {
  for (const selectedSlots of [[], ["WRIST"], auctionGearSlots, auctionGearSlots.toReversed()]) {
    for (const specId of [72, 0]) {
      const actor = (slot) => ({ ...context(slot), specId });
      const route = discoverySlotNormalizer({ context: actor, selectedSlots });
      for (const type of [-1, ...Array.from({ length: 29 }, (_, i) => i), 11, 9, 17, 12]) {
        const item = record();
        item.tooltip.blocks[0].inventory_type = type;
        const entity = variantEntity(item, offer());
        const all = selectedSlots.map((slot) => normalizeGearCandidate(entity, actor(slot)));
        const expected = all.filter(
          (c, i) =>
            !i ||
            all[0].rejectionReasons.includes("specialization_unverified") ||
            auctionSummarySlotMatch(type, [c.slotType]) !== false,
        );
        assert.deepEqual(route(entity), expected);
      }
    }
  }
});
test("a cached inventory route never reuses bonuses or eligibility", () => {
  const route = discoverySlotNormalizer({ selectedSlots: auctionGearSlots, context });
  const wrist = (bonus, level) =>
    route(variantEntity(record(), offer(bonus), level)).find((c) => c.slotType === "WRIST");
  const first = wrist(1, 80);
  assert.ok(first.eligible);
  assert.ok(wrist(2, 82).rejectionReasons.includes("level_restricted"));
  const next = wrist(3, 81);
  assert.ok(next.eligible);
  assert.deepEqual(next.variants[0].bonusIds, [3]);
  assert.deepEqual(first.variants[0].bonusIds, [1]);
});
