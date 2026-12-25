import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { gunzipSync } from "node:zlib";
import { assertScaledDiscovery } from "./scaled-discovery.mjs";
import { readMarket } from "../../../scripts/replay-auction-region.mjs";
import { catalogRestrictions } from "../../../scripts/replay-auction-necklaces.mjs";
import {
  matchesTrinketCurve,
  scaledTrinketControl,
  scaledTrinketVariant,
} from "../../../lib/wow/auctionTrinketBudget.ts";
import { auctionVariantKey } from "../../../lib/wow/auctionItemVariant.ts";

const root = fileURLToPath(new URL("./fixtures/us-20261225-0018", import.meta.url));
const region = readMarket(root);
const id = 121181,
  engine = "SimulationCraft 1210-01 · 18428cd";
const ref = JSON.parse(readFileSync(join(root, "trinkets/trinket.references.json"))).find(
  (r) => r.offer.itemId === id,
);
const { files } = JSON.parse(gunzipSync(readFileSync(join(root, "trinket-tarot.json.gz"))));
const control = files["trinketrefs.scores.json"].variants.find((r) => r.itemId === id);
const facts = new Map([...files["trinket.scores.json"].variants, control].map((v) => [v.key, v]));
const offers = [...region.realms.values()].flatMap((m) =>
  m.offers.filter((o) => o.itemId === id && o.buyoutCopper <= 12500000),
);
const entity = { ...catalogRestrictions(region, root, true).get(id), inventoryType: 12, itemLevel: ref.itemLevel };
test("Mangler's Mark verifies the preview at 59 and the four live suffixes at 40", () => {
  assert.equal(offers.length, 4);
  assert.equal(control.itemLevel, 1);
  assert.equal(ref.itemLevel, 59);
  assert.ok(scaledTrinketControl(ref, control, engine));
  assert.ok(!scaledTrinketControl(ref, control, "other"));
  assert.ok(!scaledTrinketControl({ ...ref, stats: [] }, control, engine));
  assert.ok(!scaledTrinketControl({ ...ref, itemLevel: 40 }, control, engine));
  assert.ok(!scaledTrinketControl(ref, { ...control, itemLevel: 59 }, engine));
  for (const o of offers) {
    const n = facts.get(auctionVariantKey(o));
    assert.equal(n.itemLevel, 40);
    assert.ok(scaledTrinketVariant(o, n));
    for (const patch of [
      { nativeContentTuningV1: [331, 90] },
      { itemLevel: 59 },
      { stats: { ...n.stats, agility: 12 } },
      { nativeNoItemEffects: false },
      { key: control.key },
    ])
      assert.ok(!scaledTrinketVariant(o, { ...n, ...patch }));
    for (const patch of [
      { bonusIds: [...o.bonusIds, 1808] },
      { bonusIds: [...o.bonusIds, 6654] },
      { modifiers: [] },
      {
        modifiers: [
          { type: 9, value: 30 },
          { type: 28, value: 331 },
        ],
      },
    ]) {
      const changed = { ...o, ...patch };
      assert.ok(!scaledTrinketVariant(changed, { ...n, key: auctionVariantKey(changed) }));
    }
  }
});
for (const fullMarket of [true, false])
  test("trinket discovery rejects a corrupted suffix independently, fullMarket=" + fullMarket, () =>
    assertScaledDiscovery({ offers, id, entity, ref, facts, engine, slot: "TRINKET_1", fullMarket }),
  );

test("an inverted tuning range cannot qualify a simulated level-one trinket for purchase", () => {
  const shell = region.realms.get(3693).offers.find((o) => o.auctionId === 1861917828);
  assert.equal(shell.itemId, 67152);
  const native = facts.get(auctionVariantKey(shell));
  assert.equal(native.itemLevel, 1);
  assert.deepEqual(native.nativeContentTuningV1, [1828, 1]);
  assert.ok(matchesTrinketCurve(shell, native));
  assert.ok(!scaledTrinketVariant(shell, native));
});

test("legacy type 13 scales before the squish and rejects mixed bonus families", () => {
  const legacy = [...region.realms.values()]
    .flatMap((m) => m.offers)
    .filter(
      (o) =>
        o.modifiers.length === 1 &&
        o.modifiers[0].type === 9 &&
        o.bonusIds.some((b) => [1812, 3915, 3959, 3960, 4760].includes(b)),
    );
  const verified = new Set();
  for (const o of legacy) {
    const n = facts.get(auctionVariantKey(o));
    if (!n) continue;
    if (o.bonusIds.includes(1808)) {
      assert.ok(!scaledTrinketVariant(o, n));
      continue;
    }
    assert.ok(scaledTrinketVariant(o, n));
    verified.add(o.itemId);
    assert.ok(!scaledTrinketVariant(o, { ...n, itemLevel: n.itemLevel + 1 }));
    for (const patch of [
      { modifiers: [] },
      { bonusIds: [...o.bonusIds, 6654] },
      { bonusIds: [...o.bonusIds, 1812] },
      { modifiers: [{ type: 9, value: 0 }] },
    ]) {
      const changed = { ...o, ...patch };
      assert.ok(!scaledTrinketVariant(changed, { ...n, key: auctionVariantKey(changed) }));
    }
  }
  assert.ok(verified.has(121126) && verified.has(118882) && verified.has(87498));
});
