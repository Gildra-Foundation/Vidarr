import assert from "node:assert/strict";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { replayModern } from "../../../scripts/replay-auction-modern-base.mjs";

for (const snapshot of ["eu-20261225-0022", "us-20261225-0018"]) {
  test(snapshot + " validates every added roll and both sides of the tuning filter", async () => {
    const root = fileURLToPath(new URL("./fixtures/" + snapshot, import.meta.url));
    const eu = snapshot.startsWith("eu");
    const results = await replayModern(root, "scaled");
    assert.deepEqual(
      results.map((r) => r.spec),
      [72, 251],
    );
    for (const r of results) {
      const s = r.service;
      assert.equal(r.unchanged, eu ? 418 : 578);
      assert.equal(r.counts.admitted, eu ? 492 : 890);
      assert.equal(s.counts.admitted, eu ? 487 : 862);
      assert.equal(r.scaled.lots, eu ? 33 : 133);
      assert.equal(r.scaled.variants, eu ? 33 : 119);
      assert.equal(r.states, eu ? 510 : 684);
      assert.equal(s.states, eu ? 510 : 678);
      assert.equal(s.options, eu ? 227 : 221);
      assert.equal(r.scaled.equipped.length, eu ? 2 : 9);
      assert.deepEqual(
        s.distinct,
        eu
          ? { hits: r.spec === 72 ? 383 : 367, thresholds: 404 }
          : { hits: r.spec === 72 ? 405 : 410, thresholds: 416 },
      );
      assert.equal(s.decisions.length, eu ? 4 : 10);
      for (const row of [r, s]) {
        for (const [, hits, total] of row.thresholds) assert.equal(hits, total);
        for (const d of row.decisions) {
          assert.ok(
            d.hit && d.sameWinner && d.samePurchase && d.sameStatus && d.sameAlternatives,
            JSON.stringify(d),
          );
          assert.ok(d.actual.price <= 1250 * 10000);
        }
      }
      assert.deepEqual(
        s.decisions.map((d) => d.actual),
        r.decisions.map((d) => d.actual),
      );
    }
  });
}
