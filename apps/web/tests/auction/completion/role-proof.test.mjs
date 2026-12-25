import { test } from "node:test";
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { measurements, confirmedReceipt } from "../../../scripts/replay-auction-role-proof.mjs";

test("replay binds ordered gear, actor, engine and precision before accepting a score", () => {
  const input = { profile: "actor", spec: 72, requests: [{ key: "+" }, { key: "a+b" }] };
  const score = {
    dpsMean: 200,
    dpsError: 0.1,
    iterations: 2000,
    confidence: 95,
    engine: "SimulationCraft 1210-01 · 18428cd",
    simcModelWarningV1: true,
  };
  const report = { sha256: hash("sha256", JSON.stringify(input)), scores: { "+": score, "a+b": score } };
  const parse = (r = report, i = input) => measurements(r, "confirm", i);
  assert.equal(parse().get("a+b").simcModelWarningV1, true);
  assert.throws(() => parse(report, { ...input, profile: "other" }));
  assert.throws(() => parse(report, { ...input, requests: input.requests.toReversed() }));
  assert.throws(() => parse({ ...report, scores: { "+": score } }));
  for (const patch of [
    { engine: "wrong" },
    { iterations: 750 },
    { confidence: 99 },
    { dpsError: -1 },
    { dpsMean: NaN },
  ]) {
    assert.throws(() => parse({ ...report, scores: { ...report.scores, "a+b": { ...score, ...patch } } }));
  }
});

test("fresh scores can veto a winner and never waive a different purchase as a mirror", () => {
  const scores = new Map(
    [
      ["+", 50],
      ["a+b", 100],
      ["b+a", 101],
      ["a+c", 75],
    ].map(([key, dps]) => [key, { dps, dpsError: 1 }]),
  );
  const check = (reasons = ["trinket_order_unresolved"]) =>
    confirmedReceipt("a+b", [...scores.keys()], scores, reasons);
  assert.ok(check());
  assert.equal(check([]), false);
  scores.get("b+a").simcModelWarningV1 = true;
  assert.equal(check(), false);
  scores.get("b+a").simcModelWarningV1 = false;
  scores.get("a+c").dps = 99;
  assert.equal(check(), false);
  scores.get("a+c").dps = 75;
  scores.get("+").dps = 99;
  assert.equal(check(), false);
});
