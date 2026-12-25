import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { archive, readMarket } from "./replay-auction-region.mjs";
import { upgradePlan } from "./replay-auction-ring-upgrades.mjs";
import { loadScores, checkSwaps, screenUpgrades, screenError } from "./replay-auction-upgrade-combat.mjs";

const baseline = { key: "+", cost: 0 };
const order = (scores) => (a, b) =>
  scores.get(b.key).dps - scores.get(a.key).dps || a.cost - b.cost || a.key.localeCompare(b.key);

// Commit all selection paths before reading the independent audit seed.
// The paired experiment has one scored placement per physical purchase.
export function freezeBudgets({ realm, unique, prefixes }, screen, full) {
  const index = new Map(unique.map((r) => [r.key, r]));
  const pooled = new Map(
    unique.map(({ key }) => [key, { dps: (100 * screen.get(key).dps + 750 * full.get(key).dps) / 850 }]),
  );
  const best = (rows, scores) => rows.slice().sort(order(scores)).slice(0, 5);
  const scenarios = prefixes.map(({ cost, production, band, short }) => {
    const available = unique.filter((r) => r.cost <= cost);
    const rows = (keys) =>
      keys.map((k) => {
        const r = index.get(k);
        assert.ok(r && r.cost <= cost);
        return r;
      });
    return {
      cost,
      available,
      paths: {
        screen: rows(production),
        distinct: rows(short),
        guarded: best(rows(band), full),
        full: best(available, full),
        pooled: best(available, pooled),
      },
    };
  });
  return { realm, scenarios };
}

export function gradeBudgets({ realm, scenarios }, audit) {
  const base = audit.get("+");
  const orderAudit = order(audit);
  const paths = {};
  let clear = 0,
    keep = 0,
    upper;
  for (const { cost, available, paths: lists } of scenarios) {
    const [winner, runner] = [baseline, ...available].sort(orderAudit);
    const score = audit.get(winner.key);
    const separates = (r) => {
      const s = audit.get(r.key);
      return score.dps - s.dps > 3.6 * Math.hypot(score.dpsError, s.dpsError);
    };
    // A high-error third place may still overlap a separated runner-up.
    const resolved = [baseline, ...available].every((r) => r.key === winner.key || separates(r));
    if (resolved) clear++;
    if (winner === baseline) keep++;
    upper = {
      cost,
      key: winner.key,
      price: winner.cost,
      dps: score.dps,
      runner: audit.get(runner.key).dps,
      resolved,
    };
    for (const [method, list] of Object.entries(lists)) {
      assert.ok(list.length > 0 && list.length <= 5);
      assert.equal(new Set(list.map((r) => r.key)).size, list.length);
      const result = (paths[method] ??= {
        hits: 0,
        lossPP: 0,
        maxPP: 0,
        material: 0,
        clearMiss: 0,
        upperHit: false,
      });
      const best = [baseline, ...list].sort(orderAudit)[0];
      const loss = (100 * (score.dps - audit.get(best.key).dps)) / base.dps;
      assert.ok(loss >= 0);
      result.upperHit = best.key === winner.key;
      if (result.upperHit) result.hits++;
      else if (resolved) result.clearMiss++;
      if (loss > 0.2) result.material++;
      result.lossPP += loss;
      if (loss > result.maxPP) {
        result.maxPP = loss;
        result.worst = { cost, winner: winner.key, selected: best.key, price: winner.cost, paid: best.cost };
      }
    }
  }
  for (const r of Object.values(paths)) r.lossPP /= scenarios.length;
  return { realm, thresholds: scenarios.length, clear, keep, upper, paths };
}

export function study(plan, dir = archive, auditDir = dir) {
  const screen = loadScores(dir, plan.input, "screen"),
    full = loadScores(dir, plan.input, "full");
  for (const scores of [screen, full]) assert.equal(checkSwaps(scores).unequal, 0);
  const markets = screenUpgrades(plan, screen).map((m) => freezeBudgets(m, screen, full));
  const keys = Object.keys(plan.input.cases)
    .filter((k) => k <= k.split("+").reverse().join("+"))
    .sort();
  assert.deepEqual(
    [...new Set(["+", ...markets.flatMap((m) => m.scenarios.at(-1).available.map((r) => r.key))])].sort(),
    keys,
  );
  const audit = loadScores(auditDir, plan.input, "audit", keys);
  return {
    spec: plan.input.spec,
    screen: screenError(screen, audit),
    full: screenError(full, audit),
    markets: markets.map((m) => gradeBudgets(m, audit)),
  };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const region = readMarket();
  for (const spec of [251, 72]) {
    const plan = upgradePlan(region, spec);
    console.log(JSON.stringify(study(plan)));
  }
}
