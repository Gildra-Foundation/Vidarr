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
import { ringPlan } from "../../../scripts/replay-auction-rings.mjs";
import {
  measurements,
  screenRings,
  rankRings,
  compareRings,
} from "../../../scripts/replay-auction-ring-combat.mjs";
import { assembleRings } from "../../../scripts/replay-auction-ring-assembly.mjs";
import { auditProjection } from "../../../scripts/replay-auction-ring-response.mjs";
const plan = ringPlan(region, dir, root);
const screen = measurements(dir, plan, "screen");
const full = measurements(dir, plan, "full");
test("a resumed production search and its grouped path retain the cheapest maximum DPS ring set", async () => {
  const exhaustive = await assembleRings(region, plan, full, 12);
  const grouped = await assembleRings(region, plan, full, 12, true);
  assert.deepEqual(
    grouped.map((r) => r.picked),
    exhaustive.map((r) => r.picked),
  );
  assert.deepEqual(
    grouped.map((r) => r.measured),
    [60, 60, 18, 18, 38, 38, 8, 8, 26, 26],
  );
  assert.ok(exhaustive.every((r) => r.turns > 1 && r.total === r.measured));
  assert.equal(exhaustive.filter((r) => r.exact).length, 8);
  assert.equal(exhaustive.filter((r) => !r.cost).length, 5);
});
test("slot swaps preserve native bare pairs but do not merge replacements retaining different original rings", () => {
  for (const data of [screen, full]) {
    let same = 0,
      different = 0;
    for (const [key, value] of data) {
      const reversed = key.split("+").reverse().join("+");
      if (key >= reversed) continue;
      if (key.startsWith("+")) {
        assert.notDeepEqual(value, data.get(reversed));
        different++;
      } else {
        assert.deepEqual(value, data.get(reversed));
        same++;
      }
    }
    assert.deepEqual([same, different], [102, 39]);
  }
});
test(
  "the separable response must not be used to replace calibrated pair simulations",
  { skip: !process.env.GILDRA_TEST_SOCKET_RESPONSE },
  () => {
    const result = auditProjection(plan, screen, full);
    assert.deepEqual([result.observed, result.checked], [158, 203]);
    assert.deepEqual(
      result.quality.map((q) => [q.n, q.over, q.direct, q.guarded, q.thresholds]),
      [
        [126, 32, 28, 52, 52],
        [126, 14, 27, 52, 52],
      ],
    );
  },
);
test("an independent 2000-iteration run distinguishes two missed purchases from simple ring swaps", () => {
  const ranking = rankRings(screenRings(plan, screen), full);
  assert.deepEqual([ranking.keys.length, ranking.checked], [70, 197]);
  const confirmed = measurements(dir, plan, "confirm", ranking.keys);
  const results = compareRings(ranking, confirmed);
  const total = (k) => results.reduce((n, r) => n + r[k], 0);
  assert.deepEqual(["thresholds", "direct", "guarded"].map(total), [104, 61, 104]);
  assert.deepEqual(
    results.filter((r) => !r.samePurchase).map((r) => [r.realm, Math.round(r.directGap)]),
    [
      [127, 180],
      [1151, 435],
    ],
  );
  assert.ok(results.every((r) => r.groupMatch));
  assert.ok(
    results.every((r) =>
      r.control === "+" ? r.reference.clear && r.reference.cost === 0 : !r.reference.clear && r.reference.cost > 0,
    ),
  );
});
test("five distinct bare purchases improve coverage but do not recover both misses without expanded checks", async () => {
  const { distinctTrial } = await import("../../../scripts/replay-auction-ring-distinct.mjs");
  const { ranking, confirmed, missing } = distinctTrial(plan, dir);
  assert.deepEqual([ranking.keys.length, missing.length], [69, 13]);
  for (const [k, v] of measurements(dir + "/distinct", plan, "confirm", missing)) confirmed.set(k, v);
  const results = compareRings(ranking, confirmed);
  assert.equal(
    results.reduce((n, r) => n + r.direct, 0),
    66,
  );
  assert.equal(
    results.reduce((n, r) => n + r.guarded, 0),
    104,
  );
  assert.deepEqual(
    results.filter((r) => !r.samePurchase).map((r) => r.realm),
    [127, 1151],
  );
  assert.ok(results.every((r) => r.groupMatch));
});
