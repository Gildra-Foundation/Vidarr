import { test } from "node:test";
import assert from "node:assert/strict";
import { createAuctionBudgetFrontier } from "../../../lib/wow/auctionGearBudgetFrontier.ts";
import { compareGearSimulationResults } from "../../../lib/wow/gearSimulation.ts";

const base = { engine: "SimulationCraft test", iterations: 750, dps: 1000, dpsError: 5, confidence: 95 };
const row = (key, totalCopper, dps, dpsError = 3) => ({
  configuration: { key, totalCopper, status: "priced" },
  simulation: { ...base, dps, dpsError },
});

test("frontier retains independent confirmed and measured winners under arbitrary stream order", () => {
  const rows = Array.from({ length: 300 }, (_, i) =>
    row(String(i), (i * 37) % 120, 980 + ((i * 73) % 151), i % 4 ? 25 : 200),
  );
  for (const order of [
    rows,
    rows.toReversed(),
    rows.toSorted((a, b) => a.configuration.totalCopper - b.configuration.totalCopper),
  ]) {
    const index = createAuctionBudgetFrontier(base, 120);
    for (const entry of order) index.observe(entry);
    const lookup = index.finish();
    const prices = { measured: [], confirmed: [] };
    for (let budget = 0; budget <= 120; budget++) {
      const actual = lookup.at(budget);
      for (const group of ["measured", "confirmed"]) {
        const [best] = rows
          .filter(
            (r) =>
              r.configuration.totalCopper <= budget &&
              r.simulation.dps > base.dps &&
              (group === "measured" || compareGearSimulationResults(base, r.simulation).uncertainty.significant),
          )
          .sort(
            (a, b) =>
              b.simulation.dps - a.simulation.dps ||
              a.configuration.totalCopper - b.configuration.totalCopper ||
              a.configuration.key.localeCompare(b.configuration.key),
          );
        assert.equal(actual[group]?.configuration.key, best?.configuration.key);
        if (best?.configuration.totalCopper === budget) prices[group].push(budget);
      }
    }
    assert.deepEqual(lookup.breakpoints, prices.measured);
    assert.deepEqual(lookup.confirmedBreakpoints, prices.confirmed);
  }
});

test("same-price ties, no upgrade, original and returned object mutation", () => {
  const baseline = { ...base };
  const index = createAuctionBudgetFrontier(baseline, 200);
  baseline.dps = 2000;
  index.observe(row("d", 0, 1000));
  index.observe(row("c", 160, 1080));
  index.observe(row("b", 120, 1080));
  const a = row("a", 120, 1080);
  index.observe(a);
  a.simulation.dps = 0;
  const lookup = index.finish();
  assert.deepEqual(lookup.breakpoints, [120]);
  assert.equal(lookup.at(119).measured, undefined);
  const result = lookup.at(120).confirmed;
  assert.equal(result.simulation.dps, 1080);
  result.configuration.key = "tampered";
  assert.equal(lookup.at(200).measured.configuration.key, "a");
  assert.throws(() => index.observe(a), /closed/);
});

test("unpriced, mixed-engine and screening-only input fail closed", () => {
  const index = createAuctionBudgetFrontier(base, 500);
  for (const cost of [null, -1, 50.2, 501, Infinity])
    assert.throws(() => index.observe(row("x", cost, 1234)), /invalid_budget/);
  const bad = row("x", 32, 1234);
  bad.configuration.status = "price_unknown";
  assert.throws(() => index.observe(bad), /invalid_budget/);
  for (const patch of [{ engine: "other" }, { iterations: 100 }, { dpsError: -1 }, { dps: NaN }]) {
    const item = row("x", 88, 1300);
    Object.assign(item.simulation, patch);
    assert.throws(() => index.observe(item), /precision/);
  }
  const lookup = index.finish();
  for (const budget of [-1, 0.5, 501, NaN]) assert.throws(() => lookup.at(budget), /invalid_budget/);
});
