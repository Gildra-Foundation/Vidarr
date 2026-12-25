import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { gunzipSync } from "node:zlib";
import { replayModern } from "../../../scripts/replay-auction-modern-base.mjs";

for (const snapshot of ["eu-20261225-0022", "us-20261225-0018"]) {
  test(snapshot + " compares both Tarot slots against disabled controls and independent finalists", async () => {
    const root = fileURLToPath(new URL("./fixtures/" + snapshot, import.meta.url));
    const eu = snapshot.startsWith("eu");
    const archive = (part) =>
      JSON.parse(gunzipSync(readFileSync(join(root, "trinket-" + part + ".json.gz")))).files;
    const before = archive("modern-base"),
      after = archive("tarot");
    const results = await replayModern(root, true);
    assert.deepEqual(
      results.map((r) => r.spec),
      [72, 251],
    );
    for (const r of results) {
      assert.deepEqual(r.tarot, { paired: eu ? 9 : 7, equipped: eu ? 3 : 1, lots: { admitted: eu ? 21 : 58 } });
      assert.equal(r.counts.admitted, eu ? 459 : 757);
      assert.equal(r.counts.driver_unverified, eu ? 24 : 72);
      assert.equal(
        r.markets.reduce((n, m) => n + m[1], 0),
        eu ? 225 : 213,
      );
      assert.equal(
        r.gaps.reduce((n, g) => n + g.inBudget, 0),
        eu ? 10 : 3,
      );
      assert.equal(r.unchanged, eu ? 316 : 548);
      assert.equal(r.states, eu ? 418 : 578);
      for (const [, hits, total] of r.thresholds) assert.equal(hits, total);
      assert.deepEqual(
        r.distinct,
        eu ? { hits: r.spec === 72 ? 311 : 316, thresholds: 324 } : { hits: 368, thresholds: 368 },
      );
      assert.equal(r.decisions.length, eu ? 4 : 10);
      for (const d of r.decisions) {
        assert.ok(
          d.hit && d.sameWinner && d.samePurchase && d.sameStatus && d.sameAlternatives,
          JSON.stringify(d),
        );
      }
      for (const stage of ["selected", "oracle"]) {
        const prefix = "trinkets-" + r.spec + "." + stage;
        assert.deepEqual(after[prefix + "-keys.json"], before[prefix + "-keys.json"]);
        assert.deepEqual(after[prefix + ".json"].scores, before[prefix + ".json"].scores);
      }
    }
  });
}
