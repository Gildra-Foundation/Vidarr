import assert from "node:assert/strict";
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { archive, readMarket } from "./replay-auction-region.mjs";
import { coldModel, stage, hybrid, paired, auditBands, contenderBand } from "./replay-auction-cold.mjs";
import { rankRegion, rowsFor, decisions } from "./replay-auction-region-combat.mjs";
import { projectionErrors } from "./replay-auction-neck-response.mjs";
import { counts } from "./replay-auction-necklaces.mjs";
const write = (name, data) => writeFileSync(join(archive, name + ".json"), JSON.stringify(data), { mode: 0o600 });

// All fixed caps share the same screen. Only the independently affordable
// receipts at each cap can compete, including the cost of the gem.
export function budgetPlans(region, model, screen, caps = [100, 500, 10000, null]) {
  const scored = { ...model, scores: paired(screen) };
  const markets = [...region.realms.values()].map((m) => [m.connectedRealmId, rowsFor(m, region.prices, scored)]);
  return caps.map((gold) => {
    const keys = new Set();
    const scenarios = [];
    for (const [realm, rows] of markets) {
      for (const mode of ["empty", "equipped"]) {
        const eligible = rows.filter(
          (r) => (r.auction || mode === "equipped") && (gold === null || r.cost <= gold * 10000),
        );
        const band = contenderBand(eligible);
        const costs = new Map();
        for (const r of eligible) {
          const k = r.configuration.key;
          costs.set(k, Math.min(costs.get(k) ?? Infinity, r.cost));
        }
        for (const k of band) keys.add(k);
        keys.add(mode + "/0");
        scenarios.push({ realm, mode, costs, band });
      }
    }
    return { gold, scenarios, keys: [...keys].sort() };
  });
}
const uniqueKeys = (rows) => [...new Set(rows.flatMap((r) => [r.mode + "/0", ...r.shortlist]))].sort();
function order(scores, costs) {
  return (a, b) => scores.get(b).dps - scores.get(a).dps || costs.get(a) - costs.get(b) || a.localeCompare(b);
}
function finalists(plans, scores, full = false) {
  return plans.flatMap(({ gold, scenarios }) =>
    scenarios.map(({ realm, mode, band, costs }) => {
      const options = full ? [...costs.keys()] : band.slice();
      const shortlist = options.sort(order(scores, costs)).slice(0, 5);
      return { gold, realm, mode, shortlist, costs };
    }),
  );
}
function describe(plan) {
  return {
    gold: plan.gold,
    unique: plan.keys.length,
    checks: plan.scenarios.map((s) => s.band.length),
    available: plan.scenarios.map((s) => s.costs.size),
  };
}
// Keep the full table outside candidate selection. Expose only requested
// measurements to the re-ranking pass and cross-check the actual cold run.
export function budgetTrial(model, h, plans, run = false) {
  const oracle = stage(model, "oracle", model.keys, false).scores;
  for (const [k, v] of h.short) assert.deepEqual(v, oracle.get(k));
  const lower = new Map(plans.flatMap((p) => p.keys.map((k) => [k, oracle.get(k)])));
  const rows = finalists(plans, lower);
  const unrestricted = rows.filter((r) => r.gold === null);
  assert.deepEqual(
    unrestricted.map((r) => r.shortlist),
    h.summary.flatMap((s) => s.ranks.map((r) => r.shortlist)),
  );
  const checked = stage(model, "guardconfirm", uniqueKeys(unrestricted), false).scores;
  const all = finalists(plans, oracle, true);
  const reference = stage(model, "oracleconfirm", uniqueKeys(all), run).scores;
  for (const [k, v] of checked) if (reference.has(k)) assert.deepEqual(v, reference.get(k));
  const confirmed = new Map([...reference, ...checked]);
  const missing = uniqueKeys(rows).filter((k) => !confirmed.has(k));
  if (missing.length) for (const [k, v] of stage(model, "confirm", missing, run).scores) confirmed.set(k, v);
  return { rows, all, oracle, confirmed, reference, lower };
}
function leader(row, scores) {
  const control = row.mode + "/0",
    costs = new Map(row.costs);
  costs.set(control, 0);
  const key = [control, ...row.shortlist].sort(order(scores, costs))[0];
  return { key, copper: costs.get(key), dps: scores.get(key).dps };
}
export function quality(h, oracle) {
  const errors = projectionErrors(
    h.estimates,
    (k) => h.probes.get(k).dps,
    (k) => oracle.get(k).dps,
  );
  function stats(group) {
    const mean = (k) => group.reduce((sum, e) => sum + e[k], 0) / group.length;
    return {
      n: group.length,
      max: Math.max(...group.map((e) => e.error)),
      over: group.filter((e) => e.error > 0.5).length,
      mae: [mean("empty"), mean("equipped")],
    };
  }
  return {
    all: stats(errors),
    retained: stats(errors.filter((e) => !h.retries.has(e.id))),
    bare: stats(errors.filter((e) => e.id.endsWith("/0"))),
    socketed: stats(errors.filter((e) => !e.id.endsWith("/0"))),
  };
}
export async function auditUpdate(region, model, h, plans) {
  const { rows, all, oracle, confirmed, reference, lower } = budgetTrial(model, h, plans);
  const bands = auditBands(region, model, h.refined, oracle);
  const plain = rankRegion(region, { ...model, scores: paired(h.refined, oracle) }).flatMap((s) => s.ranks);
  const thresholds = bands.results.map((r, i) => {
    assert.equal(r.thresholds, plain[i].thresholds);
    return { ...r, plain: plain[i].hits };
  });
  const scored = { ...model, scores: paired(new Map([...h.refined, ...lower]), lower) };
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
      const ref = all.find((f) => f.realm === r.realm && f.gold === r.gold && f.mode === r.mode);
      const winner = leader(r, confirmed),
        expected = leader(ref, reference);
      if (r.gold !== null) assert.ok(Math.max(winner.copper, expected.copper) <= r.gold * 10000);
      return {
        realm: r.realm,
        mode: r.mode,
        eligible: r.costs.size,
        hit: r.shortlist.includes(ref.shortlist[0]),
        winner,
        expected,
      };
    });
    const eligible = comparisons.filter((c) => c.eligible);
    return {
      gold: plan.gold,
      checks: plan.keys.length,
      confirm: uniqueKeys(selected).length,
      eligible: eligible.length,
      hits: eligible.filter((c) => c.hit).length,
      matches: eligible.filter((c) => c.winner.key === c.expected.key).length,
      kept: eligible.filter((c) => !c.expected.copper).length,
      comparisons,
    };
  });
  return {
    quality: quality(h, oracle),
    thresholds,
    budgets,
    decision,
    checked: reference.size,
    extra: confirmed.size - reference.size,
  };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const start = performance.now();
  const region = readMarket(),
    model = coldModel(region, true);
  console.log({ keys: model.keys.length, variants: model.variants.size, lots: counts(model.lots) });
  const mode = process.argv[2];
  if (mode === "oracle" || mode === "guard") {
    write("cold.input", model.input);
    if (mode === "oracle") stage(model, "oracle", model.keys, true);
    else hybrid(region, model, true, true);
  } else {
    const h = hybrid(region, model, false, true),
      plans = budgetPlans(region, model, h.refined);
    console.log(JSON.stringify(plans.map(describe)));
    if (mode === "budgets") budgetTrial(model, h, plans, true);
    else if (mode === "audit") console.log(JSON.stringify(await auditUpdate(region, model, h, plans)));
    else assert.equal(mode, "plan");
  }
  console.log({ mode, ms: performance.now() - start, nodePeakKiB: process.resourceUsage().maxRSS });
}
