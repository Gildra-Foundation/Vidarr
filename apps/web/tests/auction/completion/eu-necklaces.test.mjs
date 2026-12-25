import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { archive, readMarket } from "../../../scripts/replay-auction-region.mjs";
import { auditNecks, counts, catalogRestrictions } from "../../../scripts/replay-auction-necklaces.mjs";
import { checkScaling, loadNecks, replayNecks } from "../../../scripts/replay-auction-necklace-combat.mjs";

const region = readMarket();
test("every neck lot has a unique realm receipt identity and one admission decision", () => {
  const catalog = catalogRestrictions(region);
  assert.equal(catalog.size, 12602);
  const { variants, candidates, lots, input } = auditNecks(region, archive, false);
  assert.equal(variants.size, 513);
  assert.equal(new Set(lots.map((l) => l.realm + "/" + l.auction)).size, 619);
  assert.equal(candidates.size, 194);
  assert.deepEqual(counts(lots.filter((l) => l.realm === 1925)), {
    admitted: 38,
    reference_mismatch: 21,
    effects_unverified: 4,
  });
  assert.deepEqual(counts(lots.filter((l) => l.realm === 1403)), {
    admitted: 239,
    reference_mismatch: 234,
    effects_unverified: 56,
    class_restricted: 17,
    limit_unverified: 6,
    reference_missing: 4,
  });
  for (const lot of lots) assert.equal(candidates.has(lot.key), lot.reason === "admitted");
  const proof = JSON.parse(readFileSync(join(archive, "neck.scaling.json")));
  const levels = checkScaling(input, variants, proof);
  assert.equal(levels.size, 20);
  const affected = lots.filter((l) => levels.has(l.key));
  assert.equal(affected.length, 21);
  assert.ok(affected.every((l) => l.reason === "reference_mismatch"));
  assert.equal(Math.max(...levels.values()), 328);
  proof.configs[321]++;
  assert.throws(() => checkScaling(input, variants, proof), assert.AssertionError);
});

test("replay native shortlists for every admitted necklace at each distinct price", async () => {
  const result = await replayNecks(region, archive, false, false);
  assert.deepEqual(
    result.summary.map((s) => s.receipts),
    [98, 461],
  );
  assert.equal(result.scores, 733);
  assert.equal(result.failures, 0);
  assert.deepEqual(
    result.summary.flatMap((s) => s.ranks.map((r) => [r.thresholds, r.hits, r.first, r.keep])),
    [
      [47, 47, 47, 0],
      [49, 49, 49, 5],
      [140, 140, 135, 0],
      [142, 142, 142, 13],
    ],
  );
  assert.deepEqual(
    result.sensitivity.map((s) => [s.lots, ...s.delta.map(Math.round)]),
    [
      [3, 4325, 1971],
      [18, 5689, 3335],
    ],
  );
  assert.equal(result.confirmation.length, 4);
  assert.equal(result.decisions.length, 4);
  assert.deepEqual(
    result.confirmation.map((r) => r.retained),
    [true, true, false, true],
  );
  assert.ok(result.confirmation.every((r) => !r.clear));
  for (const d of result.decisions) {
    assert.deepEqual(d.reasons, ["purchase_unresolved"]);
    assert.equal(d.recommendations, 0);
  }
  for (const entry of result.summary)
    for (const rank of entry.ranks) {
      assert.equal(rank.shortlist.length, 5);
      assert.ok(rank.thresholds > 0);
    }
});

test("the verified scaling control changes both markets without claiming a clear purchase", async () => {
  const result = await replayNecks(region, archive, false, true, true);
  assert.equal(result.counts.admitted, 298);
  assert.equal(result.counts.reference_mismatch, 234);
  assert.deepEqual(
    result.summary.map((s) => s.receipts),
    [107, 515],
  );
  assert.deepEqual(
    result.summary.flatMap((s) => s.ranks.map((r) => [r.thresholds, r.hits, r.first])),
    [
      [56, 56, 54],
      [58, 58, 56],
      [182, 182, 158],
      [184, 184, 165],
    ],
  );
  assert.deepEqual(
    result.confirmation.map((r) => r.retained),
    [true, true, false, false],
  );
  assert.ok(result.decisions.every((d) => !d.recommendations && d.reasons.includes("purchase_unresolved")));
  assert.equal(result.independent.length, 4);
  assert.ok(result.independent.every((r) => r.retained && r.clear && r.leader.endsWith("/240983")));
  assert.deepEqual(
    result.independent.map((r) => Math.round(r.gap)),
    [890, 890, 347, 347],
  );
});

test(
  "bounded Rust estimates and targeted SimC probes keep the exhaustive winner",
  { skip: !process.env.GILDRA_TEST_SOCKET_RESPONSE },
  async () => {
    const { neckResponse } = await import("../../../scripts/replay-auction-neck-response.mjs");
    const result = neckResponse(region, loadNecks(region));
    assert.deepEqual(
      [result.probes, result.native, result.estimated, result.retried, result.remaining],
      [4, 86, 348, 93, 255],
    );
    assert.equal(result.over, 27);
    assert.ok(result.max > 0.5 && result.max < 0.63);
    assert.deepEqual(
      result.ranks.map((r) => r.hits),
      [56, 58, 118, 184],
    );
    assert.deepEqual(
      result.refined.map((r) => r.hits),
      [56, 58, 182, 184],
    );
  },
);
