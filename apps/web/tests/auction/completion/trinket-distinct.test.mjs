import test from "node:test";
import assert from "node:assert/strict";
import { marketDpsShortlist } from "../../../lib/wow/auctionGearMarketFinal.ts";
import { trinketFinalistIdentity } from "../../../lib/wow/auctionTrinketPurchase.ts";
import { auctionGearPurchase } from "../../../lib/wow/auctionGearPlanner.ts";

const engine = "SimulationCraft 1210-01 · 18428cd";
function item(auctionId, costCopper, slotType = "TRINKET_1", itemId = 245752) {
  const key = "variant-" + auctionId;
  const variant = {
    key,
    contextId: 13,
    bonusIds: [12245, 12497, 13760, 13762, 13763],
    modifiers: [
      { type: 28, value: 3615 },
      { type: 42, value: auctionId },
    ],
    itemLevel: 243,
    resolution: { engine, metadataVersion: 3 },
  };
  return {
    auctionId,
    id: [auctionId, slotType, key].join(":"),
    quantity: 1,
    variantKey: key,
    costCopper,
    candidate: { slotType, inventoryType: 12, itemId, constraints: { setId: 1458 }, variants: [variant] },
  };
}
function receipt(...options) {
  const cost = options.reduce((acc, o) => acc + o.costCopper, 0);
  const optionIds = options.map((o) => o.id);
  return {
    optionIds,
    purchases: options.map(auctionGearPurchase),
    simulation: { engine, dps: 1200, dpsError: 5, iterations: 750, confidence: 95 },
    configuration: {
      key: optionIds.join("+"),
      status: "priced",
      itemsCopper: cost,
      totalCopper: cost,
      consumables: [],
      slots: options.map((o) => ({
        slotType: o.candidate.slotType,
        variantKey: o.variantKey,
        gemIds: [],
        enchantId: 0,
      })),
    },
  };
}
test("a cheaper native duplicate takes one place while the reverse and three other combat requests remain distinct", () => {
  const items = [
    ...Array.from({ length: 6 }, (_, i) => item(i + 1, 60 - i)),
    item(7, 70, "TRINKET_2"),
    ...Array.from({ length: 3 }, (_, i) => item(i + 8, 80 + i, "TRINKET_1", 245829 + i)),
  ];
  const identity = trinketFinalistIdentity(new Map(items.map((o) => [o.id, o])), engine);
  for (const order of [items, items.toReversed()]) {
    const shortlist = marketDpsShortlist(identity);
    for (const o of order) {
      const row = receipt(o);
      shortlist.offer(row.configuration, () => row, row.simulation);
    }
    assert.deepEqual(
      shortlist.best.map((r) => r.purchases[0].auctionId),
      [6, 7, 8, 9, 10],
    );
  }
});
test("ordered trinket identity requires the same measured request, a validated receipt and no extra changes", () => {
  const a = item(1, 10),
    b = item(2, 20, "TRINKET_2", 245751);
  const id = trinketFinalistIdentity(
    new Map([
      [a.id, a],
      [b.id, b],
    ]),
    engine,
  );
  assert.equal(trinketFinalistIdentity(new Map(), "other"), undefined);
  const key = id(receipt(a, b));
  assert.ok(key);
  assert.equal(id(receipt(b, a)), key);
  for (const mutate of [
    (r) => r.configuration.consumables.push({}),
    (r) => (r.simulation.simcModelWarningV1 = true),
    (r) => r.purchases[0].auctionId++,
    (r) => r.configuration.slots[0].gemIds.push(1),
    (r) => r.configuration.totalCopper++,
    (r) => r.optionIds.pop(),
    (r) => (r.configuration.ownedChanges = [{}]),
    (r) => (r.removedSlots = ["TRINKET_1"]),
  ]) {
    const row = receipt(a, b);
    mutate(row);
    assert.equal(id(row), undefined);
  }
  const other = receipt(a, b);
  other.simulation.dps++;
  assert.notEqual(id(other), key);
  a.candidate.variants[0].bonusIds.push(13800);
  assert.notEqual(id(receipt(a, b)), key);
  a.candidate.variants[0].modifiers.push({ type: 99, value: 1 });
  assert.equal(id(receipt(a, b)), undefined);
});
