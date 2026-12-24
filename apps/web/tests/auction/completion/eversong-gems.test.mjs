import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { readEversongEvidence } from "../../../scripts/replay-auction-eversong.mjs";
import { gemEvidence, replayGems } from "../../../scripts/replay-auction-eversong-gems.mjs";

const read = (suffix) =>
  readFileSync(new URL("./fixtures/eversong/neck100-v3." + suffix, import.meta.url), "utf8");
const { full } = readEversongEvidence(read("measurements.jsonl"));
const gems = JSON.parse(read("gems.json"));

test("Eversong verifies the archived gem purchases against current socket rules and real ladders", async () => {
  const report = await replayGems(full, gems);
  assert.equal(report.count, 57);
  assert.equal(report.missingPrices, 227);
  assert.deepEqual(report.best, { lot: 1208692066, gem: 240855, copper: 918000, dps: 176468.64424891068 });
  assert.equal(report.bare.lot, 1208295754);
  assert.ok(report.baseline > report.best.dps);
});

test("replay rejects stale quotes, missing stock and altered physical costs", async () => {
  for (const change of [
    (a) => (a.quotes.sourceUpdatedAt = "2026-11-18T21:24:38Z"),
    (a) => (a.quotes.prices[a.costs.rows[0].gemPrices[0].itemId].ladder = []),
    (a) => a.costs.rows[0].affordablePhysicalOptions[0].totalCopper++,
  ]) {
    const archive = gemEvidence();
    change(archive);
    await assert.rejects(replayGems(full, gems, archive), assert.AssertionError);
  }
});
