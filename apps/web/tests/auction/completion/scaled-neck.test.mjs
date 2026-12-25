import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { assertScaledDiscovery } from "./scaled-discovery.mjs";
import { archive, readMarket } from "../../../scripts/replay-auction-region.mjs";
import { catalogRestrictions } from "../../../scripts/replay-auction-necklaces.mjs";
import { scaledNeckControl, scaledNeckVariant } from "../../../lib/wow/auctionNeckBudget.ts";
import { auctionVariantKey } from "../../../lib/wow/auctionItemVariant.ts";
import { nativeMatchesItemReference } from "../../../lib/wow/auctionItemReference.ts";
const region = readMarket(),
  id = 271638,
  engine = "SimulationCraft 1210-01 · 18428cd";
const load = (name) => JSON.parse(readFileSync(join(archive, name + ".json")));
const ref = load("neck.references").find((r) => r.offer.itemId === id);
const control = load("neckrefs.scores").variants.find((v) => v.itemId === id);
const facts = new Map([...load("neck.scores").variants, control].map((v) => [v.key, v]));
const offers = [...region.realms.values()].flatMap((m) => m.offers.filter((o) => o.itemId === id));
const entity = { ...catalogRestrictions(region).get(id), inventoryType: 2, itemLevel: 219 };
test("both control budgets and every live instance must match independently", () => {
  assert.ok(!nativeMatchesItemReference(ref, control));
  assert.ok(scaledNeckControl(ref, control, engine));
  assert.ok(!scaledNeckControl(ref, control, "other"));
  const changed = structuredClone(ref);
  changed.stats[0].value++;
  assert.ok(!scaledNeckControl(changed, control, engine));
  assert.ok(!scaledNeckControl(ref, { ...control, itemLevel: 49 }, engine));
  assert.equal(offers.length, 21);
  for (const offer of offers) {
    const n = facts.get(auctionVariantKey(offer));
    assert.ok(scaledNeckVariant(offer, n));
    for (const key in n.stats)
      assert.ok(!scaledNeckVariant(offer, { ...n, stats: { ...n.stats, [key]: n.stats[key] + 1 } }));
    for (const patch of [
      { itemLevel: n.itemLevel + 1 },
      { nativeContentTuningV1: undefined },
      { nativeNoItemEffects: false },
      { key: control.key },
      { stats: { ...n.stats, strength: 1 } },
    ])
      assert.ok(!scaledNeckVariant(offer, { ...n, ...patch }));
    for (const patch of [
      { contextId: 0 },
      { bonusIds: [...offer.bonusIds, 777] },
      { modifiers: offer.modifiers.slice(1) },
    ]) {
      const changed = { ...offer, ...patch };
      assert.ok(!scaledNeckVariant(changed, { ...n, key: auctionVariantKey(changed) }));
    }
  }
});
for (const fullMarket of [true, false])
  test("production discovery isolates a corrupt sibling, fullMarket=" + fullMarket, () =>
    assertScaledDiscovery({ offers, id, entity, ref, facts, engine, slot: "NECK", fullMarket }),
  );
