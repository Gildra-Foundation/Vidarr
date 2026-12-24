import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  compareNeckCoverage,
  readEversongEvidence,
  verifyEversong,
} from "../../../scripts/replay-auction-eversong.mjs";

function evidence(name) {
  return readEversongEvidence(
    readFileSync(new URL("./fixtures/eversong/" + name + ".measurements.jsonl", import.meta.url), "utf8"),
  );
}

for (const [name, lots, options, measured, lot, cost] of [
  ["finger10000", 337, 199, 81, 1206425365, 30005800],
  ["neck10000", 177, 83, 52, 1208716951, 4006000],
  ["shoulder500", 164, 6, 5, 1204329542, 1500000],
  ["neck100-v3", 49, 38, 15, 1208295754, 770000],
]) {
  test("Eversong " + name + " reconciles physical purchases with exhaustive SimC", async () => {
    const { full, bare } = evidence(name);
    const report = await verifyEversong(name, full, bare);
    assert.deepEqual([report.lots, report.options, report.measured], [lots, options, measured]);
    assert.ok(report.winnerInFive);
    const [equipped, empty] = report.runs;
    assert.equal(equipped.spent, 0);
    assert.equal(equipped.confirmed, null);
    assert.equal(empty.lot, lot);
    assert.equal(empty.confirmed, lot);
    assert.equal(empty.spent, cost);
    if (name === "finger10000")
      assert.deepEqual(report.errors, [{ itemId: 258910, error: "item_variant_unverified", lots: [1208383903] }]);
    else assert.deepEqual(report.errors, []);
  });
}

test("four exact archived offers restore the cheaper neck winner at the larger budget", async () => {
  const report = await compareNeckCoverage(evidence("neck10000"), evidence("neck100-v3"));
  assert.equal(report.options, 87);
  assert.equal(report.measured, 56);
  assert.equal(report.runs[1].confirmed, 1208295754);
  assert.equal(report.runs[1].spent, 770000);
  assert.equal(report.runs[0].spent, 0);
});

test("inconsistent evidence cannot silently narrow the full comparison", async () => {
  const name = "shoulder500";
  const { full, bare } = evidence(name);
  const row = Object.values(full.scores).find((v) => v.finalist);
  row.finalist.dpsMean += 1;
  row.finalist.dps += 1;
  await assert.rejects(verifyEversong(name, full, bare), assert.AssertionError);
  const other = evidence("neck10000");
  await assert.rejects(verifyEversong(name, other.full, bare), assert.AssertionError);
});
