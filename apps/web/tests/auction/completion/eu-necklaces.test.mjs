import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { archive, readMarket } from "../../../scripts/replay-auction-region.mjs";
import { auditNecks, counts, catalogRestrictions } from "../../../scripts/replay-auction-necklaces.mjs";
import { checkScaling } from "../../../scripts/replay-auction-necklace-combat.mjs";

const region = readMarket();
test("every neck lot has a unique realm receipt identity and one admission decision", () => {
  const catalog = catalogRestrictions(region);
  assert.equal(catalog.size, 12602);
  const { variants, candidates, lots, input } = auditNecks(region);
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
