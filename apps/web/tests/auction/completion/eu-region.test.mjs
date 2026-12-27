import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { gunzipSync } from "node:zlib";
import { archive, classify, readMarket, prepareRegion } from "../../../scripts/replay-auction-region.mjs";
import { confirmRegion, replayRegion, decisions } from "../../../scripts/replay-auction-region-combat.mjs";
import { exactCommodityQuote } from "../../../lib/wow/auctionGearCost.ts";
const region = readMarket();
test("every physical EU auction enters a disjoint category in both connected realms", () => {
  const counts = classify(region);
  assert.deepEqual(
    counts.map((r) => [r.realm, r.total, r.battlePets, r.gear, r.nonGear, r.unknown, r.gearUnsupported]),
    [
      [1925, 15140, 2736, 6242, 6162, 0, 0],
      [1403, 60178, 7370, 38925, 13883, 0, 0],
    ],
  );
  assert.deepEqual(
    counts.map((r) => r.budgets.map((b) => b.lots)),
    [
      [1981, 4434, 9639],
      [3445, 15036, 42358],
    ],
  );
  assert.equal(prepareRegion(region).variants.length, 57);
});

test("verify all 191859 original regional listings against exact WASM level costs and missing stock", () => {
  const { auctions } = JSON.parse(gunzipSync(readFileSync(join(archive, "commodities.json.gz"))));
  assert.equal(auctions.length, 191859);
  const totals = new Map();
  for (const lot of auctions) {
    const row = totals.get(lot.item.id) ?? { units: 0, copper: 0, min: Infinity, lots: 0 };
    row.units += lot.quantity;
    row.copper += lot.unit_price * lot.quantity;
    row.min = Math.min(row.min, lot.unit_price);
    row.lots++;
    totals.set(lot.item.id, row);
  }
  assert.equal(totals.size, 10627);
  assert.equal(Object.keys(region.prices).length, totals.size);
  for (const [id, { units, copper, min, lots }] of totals) {
    const quote = region.prices[id];
    assert.equal(quote.lots, lots);
    assert.equal(quote.quantity, units);
    assert.ok(Number.isSafeInteger(copper));
    assert.equal(exactCommodityQuote(quote.ladder, 1).totalCopper, min);
    assert.equal(exactCommodityQuote(quote.ladder, units).totalCopper, copper);
    const excess = exactCommodityQuote(quote.ladder, units + 1);
    assert.equal(excess.totalCopper, null);
    assert.equal(excess.missingQuantity, 1);
  }
});

test(
  "a full-price update reuses combat only for identical changes and rejects uncertain upgrades",
  async () => {
    const { summary, trials, changed } = replayRegion(region);
    assert.equal(changed, 75);
    assert.deepEqual(
      summary.map((r) => r.receipts),
      [59, 254],
    );
    assert.deepEqual(
      summary.flatMap((r) => r.ranks.map((x) => x.thresholds)),
      [30, 32, 54, 56],
    );
    for (const { ranks } of summary)
      for (const r of ranks) {
        assert.equal(r.hits, r.thresholds);
        assert.equal(r.worstLoss, 0);
        assert.equal(r.shortlist.length, 5);
      }
    const controls = confirmRegion(region, summary);
    assert.deepEqual(
      controls.map((c) => c.retained),
      [true, true, false, true],
    );
    assert.equal(controls[2].cost, 459847200);
    assert.equal(controls[1].cost, 4297200);
    assert.ok(controls.every((c) => !c.clear));
    const outcomes = await decisions(region, summary);
    assert.equal(outcomes.length, 4);
    for (const d of outcomes) {
      assert.equal(d.recommendations, 0);
      assert.deepEqual(d.reasons, ["purchase_unresolved"]);
    }
    assert.deepEqual(
      trials.map(({ source, target, hit }) => [source, target, hit]),
      [
        ["original", "confirm", 43],
        ["original", "second", 51],
        ["first", "confirm", 53],
        ["first", "second", 55],
      ],
    );
    assert.throws(
      () => confirmRegion(region, summary, { sha256: "another market", scores: {} }),
      assert.AssertionError,
    );
  },
);
