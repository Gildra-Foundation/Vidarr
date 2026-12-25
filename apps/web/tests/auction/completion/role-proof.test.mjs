import { test } from "node:test";
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import {
  measurements,
  confirmedReceipt,
  completedConfirmations,
  auditFinalists,
  receiptItems,
  compareDeckControl,
  checkRoleCoverage,
} from "../../../scripts/replay-auction-role-proof.mjs";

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

test("the entire M40 roster is required and a duplicated actor cannot hide a missing spec", () => {
  const roster = Array.from({ length: 38 }, (_, id) => ({ spec: "s" + id, id }));
  const checks = new Map(roster.map((row) => [row.spec, {}]));
  checkRoleCoverage(roster, checks);
  assert.throws(() => checkRoleCoverage(roster.slice(1), checks));
  assert.throws(() => checkRoleCoverage(roster.with(1, roster[0]), checks));
  assert.throws(() => checkRoleCoverage(roster.with(1, { spec: "new", id: 1 }), checks));
});
test("M40 checks both positions independently and preserves the model warning", () => {
  const requests = ["trinket1", "trinket2"].map((slot) => ({
    key: slot,
    gearChanges: [{ slot, itemId: 245855, bonusIds: [] }],
  }));
  const scores = new Map([
    ["+", { dps: 200.00049 }],
    ["trinket1", { dps: 180 }],
    ["trinket2", { dps: 190, simcModelWarningV1: true }],
  ]);
  const row = { means: [200, 180, 190], warning: true };
  compareDeckControl(row, requests, scores);
  assert.throws(() => compareDeckControl({ ...row, warning: false }, requests, scores));
  assert.throws(() => compareDeckControl({ ...row, means: [200, 190, 180] }, requests, scores));
  assert.throws(() => compareDeckControl(row, requests.slice(1), scores));
  scores.get("+").dps = 200.00051;
  assert.throws(() => compareDeckControl(row, requests, scores));
});

test("receipt needs distinct existing auctions, exact variants and the full buyout within budget", () => {
  const offers = [
    { auctionId: 1, key: "a", itemId: 123, quantity: 1, buyoutCopper: 400 },
    { auctionId: 2, key: "b", itemId: 456, quantity: 1, buyoutCopper: 100 },
  ];
  const check = (patch = {}, lots = offers, budget = 500) =>
    receiptItems({ key: "a+b", auctions: [2, 1], copper: 500, ...patch }, lots, (o) => o.key, budget);
  assert.deepEqual(check(), [456, 123]);
  assert.deepEqual(check({ key: "+b", auctions: [2], copper: 100 }), [456]);
  for (const patch of [{ key: "a+c" }, { auctions: [1, 1] }, { auctions: [1, 3] }, { copper: 499 }, { key: "+" }])
    assert.throws(() => check(patch));
  assert.throws(() => check({}, offers, 499));
  assert.throws(() => check({}, [...offers, offers[0]]));
  assert.throws(() => check({}, [offers[0], { ...offers[1], quantity: 0 }]));
});

test("holdout requires an identical baseline and complete disjoint measurements", () => {
  const a = { dps: 100, dpsError: 0.1 },
    b = { dps: 105, dpsError: 0.1 },
    c = { dps: 110, dpsError: 0.1 };
  const checked = new Map([
      ["+", a],
      ["a+", b],
    ]),
    extra = new Map([
      ["+", a],
      ["+a", c],
    ]);
  const rows = [{ key: "a+" }, { key: "+a" }],
    requests = [{ key: "+" }, ...rows];
  const scores = completedConfirmations(checked, extra, requests);
  assert.throws(() =>
    completedConfirmations(
      checked,
      new Map([
        ["+", b],
        ["+a", c],
      ]),
      requests,
    ),
  );
  assert.throws(() => completedConfirmations(checked, extra, requests.slice(1)));
  assert.throws(() => completedConfirmations(checked, checked, requests));
  const audit = auditFinalists(rows, ["a+"], scores, { key: "a+", dps: 105 });
  assert.equal(audit.hit, false);
  assert.equal(audit.lossPct, 5);
  assert.equal(audit.receiptSeparated, false);
  assert.deepEqual(auditFinalists([], [], scores), { offers: false });
  assert.throws(() => auditFinalists(rows, ["x"], scores));
  scores.set("+", { dps: 120 });
  const keep = auditFinalists(rows, ["a+"], scores);
  assert.equal(keep.upgrade, false);
  assert.equal(keep.hit, false);
  assert.equal(keep.lossPct, 0);
});
