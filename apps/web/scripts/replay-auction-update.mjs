import assert from "node:assert/strict";
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { archive, readMarket } from "./replay-auction-region.mjs";
import { coldModel, stage, paired } from "./replay-auction-cold.mjs";
import { rowsFor, decisions } from "./replay-auction-region-combat.mjs";
import { counts } from "./replay-auction-necklaces.mjs";
const write = (name, data) => writeFileSync(join(archive, name + ".json"), JSON.stringify(data), { mode: 0o600 });

// All fixed caps share the same SimC controls. Only the independently affordable
// receipts at each cap can compete, including the cost of the gem.
export function budgetPlans(region, model, oracle, caps = [100, 500, 10000, null]) {
  const scored = { ...model, scores: paired(oracle, oracle) };
  const markets = [...region.realms.values()].map((m) => [m.connectedRealmId, rowsFor(m, region.prices, scored)]);
  return caps.map((gold) => {
    const keys = new Set();
    const scenarios = [];
    for (const [realm, rows] of markets) {
      for (const mode of ["empty", "equipped"]) {
        const eligible = rows.filter(
          (r) => (r.auction || mode === "equipped") && (gold === null || r.cost <= gold * 10000),
        );
        const costs = new Map();
        for (const r of eligible) {
          const k = r.configuration.key;
          costs.set(k, Math.min(costs.get(k) ?? Infinity, r.cost));
        }
        for (const k of costs.keys()) keys.add(k);
        keys.add(mode + "/0");
        scenarios.push({ realm, mode, costs });
      }
    }
    return { gold, scenarios, keys: [...keys].sort() };
  });
}
const uniqueKeys = (rows) => [...new Set(rows.flatMap((r) => [r.mode + "/0", ...r.shortlist]))].sort();
function order(scores, costs) {
  return (a, b) => scores.get(b).dps - scores.get(a).dps || costs.get(a) - costs.get(b) || a.localeCompare(b);
}
function finalists(plans, scores) {
  return plans.flatMap(({ gold, scenarios }) =>
    scenarios.map(({ realm, mode, costs }) => {
      const options = [...costs.keys()];
      const shortlist = options.sort(order(scores, costs)).slice(0, 5);
      return { gold, realm, mode, shortlist, costs };
    }),
  );
}
function describe(plan) {
  return {
    gold: plan.gold,
    unique: plan.keys.length,
    available: plan.scenarios.map((s) => s.costs.size),
  };
}
// Native reference only. Confirm all five eligible leaders plus the control
// against the separate 2,000-iteration fixture for each cap and realm.
export function budgetTrial(model, oracle, plans, run = false) {
  const rows = finalists(plans, oracle);
  const confirmed = stage(model, "oracleconfirm", uniqueKeys(rows), run).scores;
  return { rows, confirmed };
}
function leader(row, scores) {
  const control = row.mode + "/0",
    costs = new Map(row.costs);
  costs.set(control, 0);
  const key = [control, ...row.shortlist].sort(order(scores, costs))[0];
  return { key, copper: costs.get(key), dps: scores.get(key).dps };
}
export async function auditUpdate(region, model, oracle, plans) {
  const { rows, confirmed } = budgetTrial(model, oracle, plans);
  const scored = { ...model, scores: paired(oracle, oracle) };
  const summary = [...region.realms].map(([realm]) => ({
    realm,
    ranks: rows
      .filter((r) => r.realm === realm && r.shortlist.length)
      .map((r) => ({
        mode: r.mode,
        shortlist: r.shortlist,
        budgetCopper: r.gold === null ? Math.max(...r.costs.values()) : r.gold * 10000,
      })),
  }));
  const decision = await decisions(region, summary, { sha256: model.sha256, measured: confirmed }, scored);
  const budgets = plans.map((plan) => {
    const selected = rows.filter((r) => r.gold === plan.gold);
    const comparisons = selected.map((r) => {
      const winner = leader(r, confirmed);
      if (r.gold !== null) assert.ok(winner.copper <= r.gold * 10000);
      return { realm: r.realm, mode: r.mode, eligible: r.costs.size, winner };
    });
    const eligible = comparisons.filter((c) => c.eligible);
    return {
      gold: plan.gold,
      checks: plan.keys.length,
      confirm: uniqueKeys(selected).length,
      eligible: eligible.length,
      kept: eligible.filter((c) => !c.winner.copper).length,
      comparisons,
    };
  });
  return { budgets, decision, checked: confirmed.size };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const start = performance.now();
  const region = readMarket(),
    model = coldModel(region, true);
  console.log({ keys: model.keys.length, variants: model.variants.size, lots: counts(model.lots) });
  const mode = process.argv[2];
  if (mode === "oracle") {
    write("cold.input", model.input);
    stage(model, "oracle", model.keys, true);
  } else {
    const oracle = stage(model, "oracle", model.keys, false).scores;
    const plans = budgetPlans(region, model, oracle);
    console.log(JSON.stringify(plans.map(describe)));
    if (mode === "budgets") budgetTrial(model, oracle, plans, true);
    else if (mode === "audit") console.log(JSON.stringify(await auditUpdate(region, model, oracle, plans)));
    else assert.equal(mode, "plan");
  }
  console.log({ mode, ms: performance.now() - start, nodePeakKiB: process.resourceUsage().maxRSS });
}
