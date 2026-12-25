import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { replayModern } from "../../../scripts/replay-auction-modern-base.mjs";

for (const snapshot of ["eu-20261225-0022", "us-20261225-0018"]) {
  test(
    snapshot + " preserves historical controls and validates purchases with corrected trinket levels",
    async () => {
      const root = fileURLToPath(new URL("./fixtures/" + snapshot, import.meta.url));
      const eu = snapshot.startsWith("eu");
      const results = await replayModern(root);
      assert.deepEqual(
        results.map((r) => r.spec),
        [72, 251],
      );
      for (const r of results) {
        assert.deepEqual(r.changed, eu ? [245855, 274893] : [245855, 265027, 274893]);
        assert.deepEqual(r.affected, {
          245855: { admitted: eu ? 60 : 27 },
          265027: eu ? {} : { driver_unverified: 1 },
          274893: { admitted: eu ? 3 : 2 },
        });
        assert.equal(
          Object.values(r.counts).reduce((a, b) => a + b),
          eu ? 604 : 1132,
        );
        assert.equal(r.counts.admitted, eu ? 438 : 699);
        assert.equal(
          r.markets.reduce((n, m) => n + m[1], 0),
          eu ? 210 : 202,
        );
        assert.equal(
          r.gaps.reduce((n, g) => n + g.lots, 0),
          r.counts.driver_unverified,
        );
        assert.deepEqual(r.gaps[0], {
          itemId: 128978,
          expected: [["other", 226221]],
          found: [],
          baseDriversOnly: true,
          lots: eu ? 21 : 58,
          inBudget: eu ? 15 : 11,
        });
        assert.equal(r.unchanged, eu ? 288 : 508);
        assert.equal(r.states, eu ? 316 : 548);
        assert.ok(r.checked < r.states);
        assert.equal(r.runs.full, r.runs.screen);
        assert.equal(r.runs["retained-full"], r.runs["retained-screen"]);
        assert.ok(r.runs.selected > 0 && r.runs.oracle > 0);
        assert.equal(r.thresholds.length, eu ? 4 : 10);
        for (const [, guarded, total] of r.thresholds) assert.equal(guarded, total);
        assert.equal(
          r.distinct.thresholds,
          r.thresholds.reduce((n, t) => n + t[2], 0),
        );
        if (eu) assert.deepEqual(r.distinct, { hits: r.spec === 72 ? 222 : 227, thresholds: 232 });
        else assert.deepEqual(r.distinct, { hits: 340, thresholds: 340 });
        assert.equal(
          r.gaps.reduce((n, g) => n + g.inBudget, 0),
          eu ? 25 : 14,
        );
        assert.equal(r.decisions.filter((d) => d.actual.buy.length === 2).length, eu || r.spec === 72 ? 1 : 0);
        assert.equal(r.decisions.length, r.thresholds.length);
        for (const d of r.decisions) {
          assert.ok(
            d.hit && d.sameWinner && d.samePurchase && d.sameStatus && d.sameAlternatives,
            JSON.stringify(d),
          );
          assert.ok(d.actual.price <= 1250 * 10000);
          if (d.control === "MID2") assert.deepEqual(d.actual.buy, []);
          if (d.actual.reasons.includes("purchase_unresolved")) {
            assert.deepEqual(d.actual.buy, []);
            assert.ok(d.actual.alternatives.length >= 2);
          }
        }
      }
    },
  );
}
