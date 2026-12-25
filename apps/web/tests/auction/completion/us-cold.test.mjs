import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { auctionVariantKey } from "../../../lib/wow/auctionItemVariant.ts";
import { scaledNeckVariant } from "../../../lib/wow/auctionNeckBudget.ts";

process.env.GILDRA_REGION_ARCHIVE = fileURLToPath(new URL("./fixtures/us-20261225/", import.meta.url));
const { readMarket } = await import("../../../scripts/replay-auction-region.mjs");
const { coldModel, auditCold, expandedCoverage } = await import("../../../scripts/replay-auction-cold.mjs");
const region = readMarket();
const model = coldModel(region);
test("three US realms share an update and the held-out model has no EU scores", () => {
  assert.equal(region.manifest.region, "us");
  assert.deepEqual(
    region.manifest.files.map((f) => [f.id, f.rows]),
    [
      [null, 166192],
      [127, 24215],
      [3693, 19309],
      [1151, 10265],
    ],
  );
  assert.equal(model.lots.length, 499);
  assert.equal(model.variants.size, 412);
  assert.equal(model.candidates.size, 187);
  assert.equal(model.keys.length, 335);
  assert.ok(!model.scores);
  assert.equal(model.input.equipment.equipped_items.find((x) => x.slot.type === "HEAD").item.id, 249952);
  assert.equal(
    model.input.equipment.equipped_items.find((x) => x.slot.type === "HEAD").sockets[0].item.id,
    240900,
  );
});
test("client level 305 and the speed bonus are admitted only with exact stats", () => {
  const extended = coldModel(region, true);
  const extra = [...region.realms.values()].flatMap((r) =>
    r.offers.filter((o) => o.itemId === 271638 && o.bonusIds.includes(12841)),
  );
  assert.equal(extra.length, 4);
  assert.equal(extended.keys.length, 347);
  assert.equal(extra.filter((o) => o.bonusIds.includes(42)).length, 1);
  for (const offer of extra) {
    const key = auctionVariantKey(offer),
      n = model.variants.get(key);
    assert.equal(n.itemLevel, 305);
    assert.ok(!model.candidates.has(key) && extended.candidates.has(key));
    assert.ok(scaledNeckVariant(offer, n));
    assert.ok(!scaledNeckVariant(offer, { ...n, stats: { ...n.stats, speed_rating: 59 } }));
    assert.ok(!scaledNeckVariant(offer, { ...n, itemLevel: 308 }));
  }
});
