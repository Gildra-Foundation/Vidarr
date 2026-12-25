import test from "node:test";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { readMarket } from "../../../scripts/replay-auction-region.mjs";
import { auditRings, counts } from "../../../scripts/replay-auction-necklaces.mjs";
import { ringReceipts } from "../../../scripts/replay-auction-rings.mjs";
const root = fileURLToPath(new URL("./fixtures/us-20261225-0018", import.meta.url));
const dir = root + "/rings";
const region = readMarket(root);
const model = auditRings(region, dir, root);
test("five markets classify every ring offer and retain each unresolved reason", () => {
  assert.deepEqual(counts(model.lots), {
    admitted: 1485,
    reference_mismatch: 626,
    effects_unverified: 90,
    variant_unverified: 1,
    race_restricted: 3,
  });
  assert.equal(model.variants.size, 1341);
  assert.equal(model.candidates.size, 679);
  assert.ok([...model.candidates.values()].every((c) => c.inventoryType === 11 && c.slotType === "FINGER_1"));
});
test("physical ring assignments agree with independent unique and category checks before price deduplication", () => {
  const observed = [];
  for (const realm of region.realms.keys()) {
    const { options, physical, conflicts, rows } = ringReceipts(
      region,
      model,
      realm,
      [3693, 1151].includes(realm) ? 1000 : 100,
    );
    observed.push([realm, options, physical, conflicts, rows.length]);
    for (const r of rows) {
      assert.equal(r.auctions.length, r.keys.filter(Boolean).length);
      assert.ok(rows.some((other) => other.key === r.keys.slice().reverse().join("+") && other.cost === r.cost));
    }
  }
  assert.deepEqual(observed, [
    [127, 36, 436, 128, 90],
    [3693, 10, 20, 12, 20],
    [1151, 9, 58, 12, 58],
    [11, 5, 10, 0, 10],
    [3676, 24, 470, 112, 40],
  ]);
});
