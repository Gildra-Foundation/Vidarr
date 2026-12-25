import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { gunzipSync } from "node:zlib";
import { replayModern } from "../../../scripts/replay-auction-modern-base.mjs";
import { auctionVariantKey } from "../../../lib/wow/auctionItemVariant.ts";
import { scaledTrinketControl, scaledTrinketVariant } from "../../../lib/wow/auctionTrinketBudget.ts";

const directory = (snapshot) => fileURLToPath(new URL("./fixtures/" + snapshot, import.meta.url));
const data = (root, mode) =>
  JSON.parse(gunzipSync(readFileSync(join(root, "trinket-" + mode + ".json.gz")))).files;
const euRoot = directory("eu-20261225-0022");
test("Corsair's Spyglass uses its own drop level and legacy curve in both slots", () => {
  const files = data(euRoot, "legacy");
  const o = JSON.parse(gunzipSync(readFileSync(join(euRoot, "1403.json.gz")))).auctions.find(
    (a) => a.id === 1290404795,
  );
  assert.equal(o.buyout, 6000000);
  assert.equal(o.item.id, 121016);
  const offer = {
    itemId: o.item.id,
    contextId: o.item.context ?? 0,
    bonusIds: o.item.bonus_lists,
    modifiers: o.item.modifiers,
  };
  assert.deepEqual(offer.bonusIds, [1812, 607]);
  assert.deepEqual(offer.modifiers, [{ type: 9, value: 43 }]);
  const ref = JSON.parse(readFileSync(join(euRoot, "trinkets/trinket.references.json"))).find(
    (r) => r.offer.itemId === 121016,
  );
  const key = auctionVariantKey(offer);
  for (const [spec, prefix] of [
    [72, ""],
    [251, "frost-"],
  ]) {
    const control = files[prefix + "trinketrefs.scores.json"].variants.find((r) => r.itemId === 121016);
    const n = files[prefix + "trinket.scores.json"].variants.find((r) => r.key === key);
    assert.ok(scaledTrinketControl(ref, control, "SimulationCraft 1210-01 · 18428cd"));
    assert.deepEqual([ref.itemLevel, control.itemLevel, n.itemLevel], [59, 1, 17]);
    assert.deepEqual(n.stats, { agility: 5, versatility_rating: 7 });
    assert.ok(scaledTrinketVariant(offer, n));
    for (const level of [1, 48, 59]) assert.ok(!scaledTrinketVariant(offer, { ...n, itemLevel: level }));
    const changed = { ...offer, modifiers: [{ type: 9, value: 41 }] };
    assert.ok(!scaledTrinketVariant(changed, { ...n, key: auctionVariantKey(changed) }));
    for (const slot of [key + "+", "+" + key]) {
      const stage = (name) => files["trinkets-" + spec + "." + name + ".json"].scores[slot];
      assert.equal(stage("trace").dps, stage("screen").dps);
      assert.equal(stage("full").n, 750);
    }
  }
});

for (const snapshot of ["eu-20261225-0022", "us-20261225-0018"]) {
  test(snapshot + " compares every eligible historical state and both fresh finalist groups", async () => {
    const eu = snapshot.startsWith("eu");
    const results = await replayModern(directory(snapshot), "legacy");
    assert.deepEqual(
      results.map((r) => r.spec),
      [72, 251],
    );
    for (const r of results) {
      assert.equal(r.unchanged, eu ? 510 : 678);
      assert.equal(r.counts.admitted, eu ? 494 : 881);
      assert.equal(r.legacy.lots, eu ? 7 : 19);
      assert.equal(r.legacy.variants, eu ? 7 : 17);
      assert.equal(r.states, eu ? 546 : 678);
      assert.deepEqual(r.legacy.equipped, eu ? [[121016, 17]] : []);
      assert.equal(r.decisions.length, eu ? 4 : 10);
      assert.ok(Object.values(r.cacheHits).every((n) => n === 0));
      for (const [, hits, total] of r.thresholds) assert.equal(hits, total);
      for (const d of r.decisions) {
        assert.ok(
          d.hit && d.sameWinner && d.samePurchase && d.sameStatus && d.sameAlternatives,
          JSON.stringify(d),
        );
      }
    }
  });
}
