import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { validatedAuctionEnhancementMetadata } from "../../../lib/wow/auctionItemVariant.ts";
import {
  compareNeckCoverage,
  prepareEversong,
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

test("Eversong resolves the public prismatic previews without trusting unknown tuning", () => {
  const audit = JSON.parse(
    readFileSync(
      new URL(
        "../../../../../reports/2026-11-16/auction-live-enhanced-performance/jewelry-public-socket-audit.json",
        import.meta.url,
      ),
    ),
  );
  const unresolved = [];
  assert.deepEqual(
    audit.map((a) => a.slot),
    ["neck", "finger"],
  );
  for (const group of audit) {
    const name = group.slot + "10000";
    const { input } = prepareEversong(name);
    const { full } = evidence(name);
    assert.equal(input.sha256, full.sha256);
    const items = new Map(group.examples.map((row) => [row.itemId, row]));
    const verified = new Set();
    let lots = 0;
    for (const variant of input.variants) {
      const native = full.scores[variant.key].native;
      const preview = items.get(variant.change.itemId);
      if (!preview) continue;
      assert.equal(variant.level, 0);
      assert.ok(preview.rejectedReference);
      if (native.error) {
        assert.equal(native.error, "item_variant_unverified");
        unresolved.push(...variant.lots);
        continue;
      }
      const metadata = validatedAuctionEnhancementMetadata(native);
      assert.equal(metadata.status, "verified");
      assert.deepEqual(
        metadata.socketColors.filter(Boolean),
        preview.sockets.map((s) => {
          assert.equal(s.socket_type.type, "PRISMATIC");
          return 14;
        }),
      );
      verified.add(native.itemId);
      lots += variant.lots.length;
    }
    assert.deepEqual(verified, new Set(items.keys()));
    assert.deepEqual([verified.size, lots], group.slot === "neck" ? [24, 63] : [34, 93]);
  }
  assert.deepEqual(unresolved, [1208383903]);
});
