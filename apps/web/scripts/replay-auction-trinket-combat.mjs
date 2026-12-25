import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { archive, readMarket } from "./replay-auction-region.mjs";
import { trinketPlan } from "./replay-auction-trinkets.mjs";
import { screenPurchases, rankRings } from "./replay-auction-ring-combat.mjs";

export function trinketScores(dir, plan, stage, keys) {
  const { spec, sha256, profile } = plan.input;
  const [n, seed] = {
    screen: [100, 34001],
    full: [750, 34002],
    confirm: [2000, 34003],
    guard: [750, 34002],
    hybrid: [2000, 34003],
    reference: [2000, 34003],
  }[stage];
  const scores = new Map();
  function read(name, expected) {
    const data = JSON.parse(readFileSync(join(dir, "trinkets-" + spec + "." + name + ".json")));
    assert.equal(data.revision, "18428cd");
    assert.equal(data.itemNames, "dbc");
    assert.equal(data.spec, spec);
    assert.equal(data.profile, profile);
    assert.equal(data.sha256, sha256);
    assert.deepEqual(Object.keys(data.scores).sort(), expected);
    for (const k of expected) {
      const row = data.scores[k];
      assert.ok(
        !scores.has(k) &&
          row.seed === seed &&
          row.n === n &&
          Number.isFinite(row.dps) &&
          row.dps > 0 &&
          Number.isFinite(row.se) &&
          row.se >= 0,
      );
      scores.set(k, { dps: row.dps, dpsError: row.se });
    }
  }
  if (keys) read(stage, keys);
  else {
    read(stage, plan.input.keys);
    read("retained-" + stage, plan.extra);
  }
  return scores;
}
export function shortlist(plan, screen) {
  const scenarios = plan.markets.flatMap((m) => [
    screenPurchases(m, "+", m.rows, screen),
    screenPurchases(
      m,
      plan.prior,
      m.upgrades.map((r) => ({ ...r, purchase: r.key, key: r.combat })),
      screen,
    ),
  ]);
  const guard = [...new Set(scenarios.flatMap((s) => [s.control, ...s.prefixes.at(-1).band]))].sort();
  return { scenarios, guard };
}
// This path can run before a full-search archive exists. Controls cost
// nothing. Purchased rows retain their physical receipts when the same
// final gear can be reached from two different initial loadouts.
export function guardedPurchases(dir, plan) {
  const { scenarios, guard } = shortlist(plan, trinketScores(dir, plan, "screen"));
  const checked = trinketScores(dir, plan, "guard", guard);
  const keys = new Set();
  const finalists = scenarios.map(({ realm, control, rows, prefixes }) => {
    const available = new Map(rows.map((r) => [r.key, r]));
    const best = prefixes
      .at(-1)
      .band.map((key) => available.get(key))
      .sort(
        (a, b) => checked.get(b.key).dps - checked.get(a.key).dps || a.cost - b.cost || a.key.localeCompare(b.key),
      )
      .slice(0, 5);
    keys.add(control);
    for (const r of best) keys.add(r.key);
    return { realm, control, best };
  });
  return { keys: [...keys].sort(), finalists, checked };
}
// Cold reference confirmation uses only the top five from 750 iterations.
// Keep it separate from the union of methods measured for diagnostics.
export function referenceKeys(plan, full) {
  const keys = new Set(["+", plan.prior]);
  for (const m of plan.markets) {
    for (const rows of [m.rows, m.upgrades]) {
      const ranked = rows
        .map((r) => ({ ...r, key: r.combat ?? r.key }))
        .sort(
          (a, b) => full.get(b.key).dps - full.get(a.key).dps || a.cost - b.cost || a.key.localeCompare(b.key),
        );
      for (const row of ranked.slice(0, 5)) keys.add(row.key);
    }
  }
  return [...keys].sort();
}
export function trinketTrial(dir, plan) {
  const screen = trinketScores(dir, plan, "screen");
  const { scenarios, guard } = shortlist(plan, screen);
  const full = trinketScores(dir, plan, "full");
  const ranking = rankRings(scenarios, full);
  assert.equal(ranking.checked, guard.length);
  const stats = scenarios.map(({ rows, control }) => {
    let maxPct = 0,
      above = 0,
      total = 0;
    for (const { key } of rows) {
      const a = screen.get(key).dps,
        b = full.get(key).dps;
      const error = Math.abs(a / b - 1) * 100;
      maxPct = Math.max(maxPct, error);
      if (error > 0.5) above++;
      total += 100 * Math.abs(a / screen.get(control).dps - b / full.get(control).dps);
    }
    return { rows: rows.length, maxPct, above, gainMaePP: total / rows.length };
  });
  return { ranking, stats, guard, full };
}
export function finishTrinkets({ ranking, stats }, scores) {
  return ranking.results.map(({ short, group, all, control, ...r }, i) => {
    const winner = (rows) => {
      const ordered = [{ key: control, cost: 0 }, ...rows].sort(
        (a, b) => scores.get(b.key).dps - scores.get(a.key).dps || a.cost - b.cost || a.key.localeCompare(b.key),
      );
      const [a, ...rest] = ordered,
        best = scores.get(a.key);
      const clear = rest.every(
        (x) => best.dps - scores.get(x.key).dps > 3.6 * Math.hypot(best.dpsError, scores.get(x.key).dpsError),
      );
      const base = scores.get(control).dps;
      return { key: a.key, price: a.cost, base, dps: best.dps, gain: 100 * (best.dps / base - 1), clear };
    };
    const reference = winner(all),
      direct = winner(short),
      guarded = winner(group);
    return {
      ...r,
      control: control === "+" ? "MID2" : "low",
      ...stats[i],
      reference,
      directMatch: direct.key === reference.key,
      guardedMatch: guarded.key === reference.key,
      guardedClear: guarded.clear,
    };
  });
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const region = readMarket(),
    dir = process.env.GILDRA_REGION_REPLAY ?? join(archive, "trinkets");
  for (const spec of [72, 251]) {
    const plan = trinketPlan(region, dir, spec);
    const write = (name, keys) =>
      writeFileSync(join(dir, "trinkets-" + spec + "." + name + ".json"), JSON.stringify(keys));
    if (process.argv[2] === "guard") {
      const { guard } = shortlist(plan, trinketScores(dir, plan, "screen"));
      write("guard-keys", guard);
      console.log(spec, guard.length);
      continue;
    }
    if (process.argv[2] === "reference") {
      const keys = referenceKeys(plan, trinketScores(dir, plan, "full"));
      write("reference-keys", keys);
      console.log(spec, keys.length);
      continue;
    }
    if (process.argv[2] === "hybrid") {
      const { keys } = guardedPurchases(dir, plan);
      write("hybrid-keys", keys);
      console.log(spec, keys.length);
      continue;
    }
    const trial = trinketTrial(dir, plan);
    if (process.argv[2] === "prepare") write("keys", trial.ranking.keys);
    else {
      const checked = trinketScores(dir, plan, "guard", trial.guard);
      for (const [key, value] of checked) assert.deepEqual(value, trial.full.get(key));
      const scores = trinketScores(dir, plan, "confirm", trial.ranking.keys);
      console.log(
        JSON.stringify({
          spec,
          guard: checked.size,
          confirm: scores.size,
          results: finishTrinkets(trial, scores),
        }),
      );
    }
  }
}
