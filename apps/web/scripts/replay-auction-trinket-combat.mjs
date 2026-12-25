import {
  compareTrinketDecisions,
  distinctFinalists,
  replayTrinketDecision,
} from "./replay-auction-trinket-finalists.mjs";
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
    fill: [750, 34002],
    hybrid: [2000, 34003],
    reference: [2000, 34003],
    selected: [2000, 34003],
    oracle: [2000, 34003],
  }[stage];
  const pieces = new Set(plan.input.variants.filter((v) => v.setId === 1458).map((v) => v.key));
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
      assert.equal(row.distinctionPieces ?? 0, k.split("+").filter((v) => pieces.has(v)).length);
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
export function shortlist(plan, screen, auditPrefixes = false) {
  const scenarios = plan.markets.flatMap((m) => [
    screenPurchases(m, "+", m.rows, screen, auditPrefixes),
    screenPurchases(
      m,
      plan.prior,
      m.upgrades.map((r) => ({ ...r, purchase: r.key, key: r.combat })),
      screen,
      auditPrefixes,
    ),
  ]);
  const guard = [...new Set(scenarios.flatMap((s) => [s.control, ...(s.prefixes.at(-1)?.band ?? [])]))].sort();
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
// Even when many physical offers share a combat request, send the best
// five distinct short measurements into the second pass for each budget.
export function distinctBand(plan, screen) {
  const { scenarios, guard } = shortlist(plan, screen);
  const initial = distinctFinalists(plan, scenarios, screen, false, 100);
  const seen = new Set(guard);
  const fill = ["+", ...initial.keys.filter((k) => !seen.has(k))].sort();
  const expanded = scenarios.map((scenario, i) => {
    const last = scenario.prefixes.at(-1);
    const band = [...new Set([...last.band, ...initial.results[i].best.map((r) => r.configuration.key)])];
    return { ...scenario, prefixes: [{ ...last, band }] };
  });
  return { expanded, guard, fill, initial };
}

export function selectDistinct(dir, plan) {
  const { expanded, guard, fill, initial } = distinctBand(plan, trinketScores(dir, plan, "screen"));
  const checked = trinketScores(dir, plan, "guard", guard);
  const added = trinketScores(dir, plan, "fill", fill);
  assert.deepEqual(added.get("+"), checked.get("+"));
  for (const [k, v] of added) checked.set(k, v);
  const selected = distinctFinalists(plan, expanded, checked, true);
  assert.deepEqual(
    selected.results.map((s) => s.best.length),
    initial.results.map((s) => s.best.length),
  );
  return { selected, checked };
}

export function trinketTrial(dir, plan) {
  const screen = trinketScores(dir, plan, "screen");
  const { scenarios, guard } = shortlist(plan, screen, true);
  const { selected, checked } = selectDistinct(dir, plan);
  const frozen = JSON.parse(readFileSync(join(dir, "trinkets-" + plan.input.spec + ".selected-keys.json")));
  assert.deepEqual(selected.keys, frozen);
  const full = trinketScores(dir, plan, "full");
  const oracle = distinctFinalists(plan, scenarios, full, false);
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
    return { rows: rows.length, maxPct, above, gainMaePP: rows.length ? total / rows.length : null };
  });
  ranking.keys = [...new Set([...ranking.keys, ...selected.keys, ...oracle.keys])].sort();
  return { ranking, stats, guard, full, selected, oracle, checked };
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
  const start = performance.now();
  const region = readMarket(),
    dir = process.env.GILDRA_REGION_REPLAY ?? join(archive, "trinkets");
  const loaded = performance.now();
  for (const spec of [72, 251]) {
    const before = performance.now();
    const plan = trinketPlan(
      region,
      dir,
      spec,
      archive,
      1250,
      process.env.GILDRA_SCALED_TRINKETS === "legacy" ? "legacy" : process.env.GILDRA_SCALED_TRINKETS === "1",
    );
    if (process.argv[2] === "bench") {
      const planned = performance.now();
      const durations = [];
      let keys;
      for (let i = 0; i < 11; i++) {
        const t = performance.now();
        const { selected } = selectDistinct(dir, plan);
        durations.push(performance.now() - t);
        if (keys) assert.deepEqual(selected.keys, keys);
        keys = selected.keys;
      }
      console.log(
        JSON.stringify({
          spec,
          loadMs: loaded - start,
          planMs: planned - before,
          selectionMedianMs: durations.sort((a, b) => a - b)[5],
          maxRssKiB: process.resourceUsage().maxRSS,
          keys: keys.length,
        }),
      );
      continue;
    }
    const write = (name, keys) =>
      writeFileSync(join(dir, "trinkets-" + spec + "." + name + ".json"), JSON.stringify(keys));
    if (["finish-oracle", "finish-selected"].includes(process.argv[2])) {
      const stage = process.argv[2].slice(7);
      let finalists, checked;
      if (stage === "oracle") {
        checked = trinketScores(dir, plan, "full");
        finalists = distinctFinalists(plan, shortlist(plan, checked).scenarios, checked, false);
      } else {
        ({ selected: finalists, checked } = selectDistinct(dir, plan));
      }
      const frozen = JSON.parse(readFileSync(join(dir, "trinkets-" + spec + "." + stage + "-keys.json")));
      assert.deepEqual(finalists.keys, frozen);
      const confirmed = trinketScores(dir, plan, stage, frozen);
      const decisions = [];
      for (const group of finalists.results) {
        const decision = await replayTrinketDecision(region, plan, group, checked, confirmed);
        decisions.push({ realm: group.realm, control: group.control, ...decision });
      }
      write("decisions", decisions);
      continue;
    }
    if (process.argv[2] === "fill") {
      const { fill } = distinctBand(plan, trinketScores(dir, plan, "screen"));
      write("fill-keys", fill);
      console.log(spec, fill.length);
      continue;
    }
    if (process.argv[2] === "selected") {
      const { selected } = selectDistinct(dir, plan);
      console.log(
        spec,
        selected.keys.length,
        selected.results.map((s) => s.best.length),
      );
      write("selected-keys", selected.keys);
      continue;
    }
    if (process.argv[2] === "guard") {
      const { guard } = shortlist(plan, trinketScores(dir, plan, "screen"));
      write("guard-keys", guard);
      console.log(spec, guard.length);
      continue;
    }
    if (process.argv[2] === "oracle") {
      const full = trinketScores(dir, plan, "full");
      const { scenarios } = shortlist(plan, full);
      const { keys } = distinctFinalists(plan, scenarios, full, false);
      write("oracle-keys", keys);
      console.log(spec, keys.length);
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
      const { checked } = trial;
      for (const [key, value] of checked) assert.deepEqual(value, trial.full.get(key));
      const scores = trinketScores(dir, plan, "confirm", trial.ranking.keys);
      console.log(
        JSON.stringify({
          spec,
          guard: checked.size,
          confirm: scores.size,
          results: finishTrinkets(trial, scores),
          decisions: await compareTrinketDecisions(region, plan, trial, scores),
        }),
      );
    }
  }
}
