import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
process.env.GILDRA_REGION_ARCHIVE = fileURLToPath(new URL("./fixtures/us-20261225-0018/", import.meta.url));
const { readMarket } = await import("../../../scripts/replay-auction-region.mjs");
const { coldModel } = await import("../../../scripts/replay-auction-cold.mjs");
const { counts } = await import("../../../scripts/replay-auction-necklaces.mjs");
const region = readMarket(),
  model = coldModel(region, true);
test("five US markets at one update bind the expanded admission rule to exact receipts", () => {
  assert.equal(region.manifest.region, "us");
  assert.ok(region.manifest.files.every((f) => f.sourceUpdatedAt === "2026-12-25T00:18:21.000Z"));
  assert.deepEqual(
    region.manifest.files.map((f) => [f.id, f.rows]),
    [
      [null, 166130],
      [127, 22894],
      [3693, 18971],
      [1151, 10258],
      [11, 41593],
      [3676, 57195],
    ],
  );
  assert.deepEqual(
    [model.itemIds.size, model.variants.size, model.candidates.size, model.keys.length],
    [236, 981, 390, 780],
  );
  assert.deepEqual(counts(model.lots), {
    admitted: 662,
    reference_mismatch: 484,
    effects_unverified: 172,
    limit_unverified: 38,
    reference_missing: 6,
    race_restricted: 2,
    class_restricted: 5,
  });
});
