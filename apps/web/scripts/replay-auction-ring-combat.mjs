import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { readMarket } from "./replay-auction-region.mjs";
import { ringPlan } from "./replay-auction-rings.mjs";
import { contenderBand } from "./replay-auction-cold.mjs";
import { marketDpsShortlist } from "../lib/wow/auctionGearMarketFinal.ts";

const controls = ["+", "empty+empty"];
const empty = (key) =>
  key
    .split("+")
    .map((v) => v || "empty")
    .join("+");
const order = (scores) => (a, b) =>
  scores.get(b.key).dps - scores.get(a.key).dps || a.cost - b.cost || a.key.localeCompare(b.key);

export function measurements(dir, plan, name, keys) {
  const data = JSON.parse(readFileSync(join(dir, name + ".json")));
  assert.equal(data.sha256, plan.input.sha256);
  assert.equal(data.profile, "e872cca507063e3d63b84e522688b4ad44b2f7f7664e50e3f5553cf3f858088c");
  assert.equal(data.revision, "18428cd");
  const [n, seed] = { screen: [100, 11521], full: [750, 11522], confirm: [2000, 11523] }[name];
  const expected = keys ?? [...new Set([...controls, ...plan.input.pairs.flatMap((k) => [k, empty(k)])])].sort();
  assert.deepEqual(Object.keys(data.scores).sort(), expected);
  return new Map(
    expected.map((k) => {
      const s = data.scores[k];
      assert.ok(
        s.n === n && s.seed === seed && s.dps > 0 && Number.isFinite(s.dps) && s.se >= 0 && Number.isFinite(s.se),
      );
      return [k, { dps: s.dps, dpsError: s.se }];
    }),
  );
}

// Generate both shortlists without opening any long simulation results.
export function screenRings(plan, screen) {
  return plan.markets.flatMap((m) =>
    controls.map((control) => {
      return screenPurchases(
        m,
        control,
        m.rows.map((r) => ({ ...r, key: control === "+" ? r.key : empty(r.key) })),
        screen,
      );
    }),
  );
}
export function screenPurchases(m, control, purchases, screen, auditPrefixes = true) {
  assert.ok(screen.has(control));
  assert.equal(new Set(purchases.map((r) => r.key)).size, purchases.length);
  const rows = purchases
    .map((r) => {
      const key = r.key;
      assert.ok(screen.has(key));
      const configuration = { key, status: "priced", itemsCopper: r.cost, totalCopper: r.cost };
      return { ...r, key, configuration, scores: [screen.get(key)] };
    })
    .sort((a, b) => a.cost - b.cost);
  if (!auditPrefixes) {
    return { realm: m.realm, gold: m.gold, control, rows, prefixes: [{ band: contenderBand(rows) }] };
  }
  const shortlist = marketDpsShortlist();
  const prefixes = [];
  contenderBand(rows, (band, cost) => {
    prefixes.push({ cost, band });
  });
  let i = 0;
  for (const p of prefixes) {
    while (i < rows.length && rows[i].cost <= p.cost) {
      const r = rows[i++],
        simulation = r.scores[0];
      shortlist.offer(r.configuration, () => ({ ...r, simulation }), simulation);
    }
    p.direct = shortlist.best.map((r) => r.key);
  }
  return { realm: m.realm, gold: m.gold, control, rows, prefixes };
}
export function rankRings(scenarios, full) {
  const required = new Set(scenarios.map((s) => s.control));
  const expanded = new Set(required);
  const results = scenarios.map(({ realm, gold, control, rows, prefixes }) => {
    const byKey = new Map(rows.map((r) => [r.key, r]));
    const rank = (keys) =>
      keys
        .map((k) => byKey.get(k))
        .sort(order(full))
        .slice(0, 5);
    let direct = 0,
      guarded = 0,
      last = { short: [], group: [], all: [] };
    for (const p of prefixes) {
      const all = rows
        .filter((r) => r.cost <= p.cost)
        .sort(order(full))
        .slice(0, 5);
      const group = rank(p.band);
      if (p.direct.includes(all[0].key)) direct++;
      if (group[0].key === all[0].key) guarded++;
      last = { short: rank(p.direct), group, all };
    }
    for (const k of prefixes.at(-1)?.band ?? []) expanded.add(k);
    for (const r of Object.values(last).flat()) required.add(r.key);
    return {
      realm,
      gold,
      control,
      direct,
      guarded,
      thresholds: prefixes.length,
      band: prefixes.at(-1)?.band.length ?? 0,
      ...last,
    };
  });
  return { results, keys: [...required].sort(), checked: expanded.size };
}
export function compareRings(ranking, confirmed) {
  return ranking.results.map(({ short, group, all, control, ...stats }) => {
    const winner = (rows) => {
      const [best, second] = [{ key: control, cost: 0 }, ...rows].sort(order(confirmed));
      const a = confirmed.get(best.key),
        b = confirmed.get(second.key);
      return {
        key: best.key,
        cost: best.cost,
        dps: a.dps,
        clear: a.dps - b.dps > 3.6 * Math.hypot(a.dpsError, b.dpsError),
      };
    };
    const reference = winner(all),
      direct = winner(short);
    const purchase = (k) => k.split("+").sort().join("+");
    return {
      ...stats,
      control,
      reference,
      shortMatch: direct.key === reference.key,
      samePurchase: purchase(direct.key) === purchase(reference.key) && direct.cost === reference.cost,
      directGap: reference.dps - direct.dps,
      groupMatch: winner(group).key === reference.key,
    };
  });
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const dir = process.env.GILDRA_REGION_REPLAY;
  const plan = ringPlan(readMarket(), dir);
  const screen = measurements(dir, plan, "screen"),
    scenarios = screenRings(plan, screen);
  const full = measurements(dir, plan, "full"),
    ranking = rankRings(scenarios, full);
  console.log({ checked: ranking.checked, confirm: ranking.keys.length });
  if (process.argv[2] === "prepare") writeFileSync(join(dir, "confirm.keys.json"), JSON.stringify(ranking.keys));
  else console.log(JSON.stringify(compareRings(ranking, measurements(dir, plan, "confirm", ranking.keys))));
}
