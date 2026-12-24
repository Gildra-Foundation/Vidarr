import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { readEversongEvidence } from "../../../scripts/replay-auction-eversong.mjs";
import { pairDomain, replayPair, screenPair } from "../../../scripts/replay-auction-eversong-pair.mjs";
import { receiptChecker } from "../../../scripts/replay-auction-receipt.mjs";

const read = (name) => readFileSync(new URL("./fixtures/eversong/" + name, import.meta.url), "utf8");
const pairs = (stage) => JSON.parse(read("pair.auction-" + stage + ".json"));
const singles = ["neck100-v3", "shoulder500"].map(
  (name) => readEversongEvidence(read(name + ".measurements.jsonl")).full,
);
const domain = () => pairDomain(pairs("candidate"), pairs("finalist"), singles);

test("Eversong neck and shoulders share one budget across all physical price boundaries", async () => {
  const data = domain();
  assert.equal(data.choices.length, 273);
  assert.equal(data.scores.finalist.empty.size, 96);
  const budgets = [...new Set(data.choices.flatMap((c) => (c.cost ? [c.cost - 1, c.cost] : [])))].sort(
    (a, b) => a - b,
  );
  for (const mode of ["equipped", "empty"]) {
    const runs = [];
    for (const budget of budgets) runs.push(await replayPair(data, budget, mode));
    assert.equal(runs.length, 202);
    for (const run of runs) {
      assert.ok(run.inFive);
      assert.ok(run.topChecked);
      assert.equal(run.checked, run.distinct);
      if (mode === "equipped") assert.equal(run.spent, 0);
    }
    const last = runs.at(-1);
    const resumed = await replayPair(data, last.budgetCopper, mode, 7);
    assert.ok(resumed.turns > 1);
    assert.deepEqual({ ...resumed, turns: 1 }, last);
    assert.equal(runs.filter((r) => r.confirmed !== null).length, mode === "empty" ? 185 : 0);
    assert.equal(runs.filter((r) => r.lots.length === 2).length, mode === "empty" ? 159 : 0);
  }
});

test("pair replay rejects missing combinations and foreign measurements", () => {
  const candidate = pairs("candidate");
  delete candidate.scores[Object.keys(candidate.scores).find((k) => k.includes("+"))];
  assert.throws(() => pairDomain(candidate, pairs("finalist"), singles), assert.AssertionError);
  const finalist = pairs("finalist");
  finalist.sources.reverse();
  assert.throws(() => pairDomain(pairs("candidate"), finalist, singles), assert.AssertionError);
});

test("either item going out of stock invalidates the combined purchase", async () => {
  const data = domain();
  const { receipt, lots } = await replayPair(data, 2270000, "empty");
  assert.equal(lots.length, 2);
  assert.deepEqual(lots, [1204329542, 1208692066]);
  assert.equal(receipt.result.totalCopper, 2160000);
  for (const id of lots) {
    const without = data.market.offers.filter((o) => o.auctionId !== id);
    assert.equal(receiptChecker(without, {})(receipt).exact, false);
    const raised = data.market.offers.map((o) =>
      o.auctionId === id ? { ...o, buyoutCopper: o.buyoutCopper + 1 } : o,
    );
    assert.equal(receiptChecker(raised, {})(receipt).exact, false);
  }
});

test("Eversong pair screening measures purchases separately from keeping the baseline", () => {
  const data = domain();
  for (const [mode, stage, method, first, mae, maxError] of [
    ["equipped", "candidate", "add", 69, 0.5761, 1.0964],
    ["equipped", "candidate", "multiply", 69, 0.3997, 0.8347],
    ["equipped", "finalist", "add", 77, 0.3733, 0.9018],
    ["equipped", "finalist", "multiply", 77, 0.2113, 0.5627],
    ["empty", "candidate", "add", 73, 0.2774, 1.2692],
    ["empty", "candidate", "multiply", 74, 0.2821, 1.2948],
    ["empty", "finalist", "add", 40, 0.1375, 0.6953],
    ["empty", "finalist", "multiply", 40, 0.1288, 0.7047],
  ]) {
    const report = screenPair(data, mode, stage, method);
    assert.equal(report.prices, 77);
    assert.equal(report.first, first);
    assert.equal(report.hit, report.prices);
    assert.equal(report.worstLoss, 0);
    assert.equal(Number(report.mae.toFixed(4)), mae);
    assert.equal(Number(report.maxError.toFixed(4)), maxError);
  }
});
