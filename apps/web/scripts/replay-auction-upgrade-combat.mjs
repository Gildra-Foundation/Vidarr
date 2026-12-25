import assert from "node:assert/strict";
import { join } from "node:path";
import { readFileSync, writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { archive, readMarket } from "./replay-auction-region.mjs";
import { upgradePlan } from "./replay-auction-ring-upgrades.mjs";
import { contenderBand } from "./replay-auction-cold.mjs";
import { ringPurchaseIdentity } from "../lib/wow/auctionGearRingMirrors.ts";
import { marketDpsShortlist } from "../lib/wow/auctionGearMarketFinal.ts";

const profiles = {
  72: "e872cca507063e3d63b84e522688b4ad44b2f7f7664e50e3f5553cf3f858088c",
  251: "e4b1548df5fe2a13aaa6be8bcfa12694870f360e612655db373e8f047e566e1a",
};
export function loadScores(dir, input, stage, keys = Object.keys(input.cases).sort()) {
  const data = JSON.parse(readFileSync(join(dir, "upgrades-" + input.spec + "." + stage + ".json")));
  assert.equal(data.sha256, input.sha256);
  assert.equal(data.profile, profiles[input.spec]);
  assert.equal(data.revision, "18428cd");
  assert.deepEqual(Object.keys(data.scores).sort(), keys);
  const [n, seed] = { screen: [100, 32601], full: [750, 32602], confirm: [2000, 32603], audit: [2000, 32604] }[
    stage
  ];
  return new Map(
    keys.map((k) => {
      const s = data.scores[k];
      assert.ok(
        s.n === n && s.seed === seed && s.dps > 0 && Number.isFinite(s.dps) && s.se >= 0 && Number.isFinite(s.se),
      );
      return [k, { dps: s.dps, dpsError: s.se }];
    }),
  );
}
const reverse = (k) => k.split("+").reverse().join("+");
const order = (data) => (a, b) =>
  data.get(b.key).dps - data.get(a.key).dps || a.cost - b.cost || a.key.localeCompare(b.key);
// Only for this paired experiment. Empty slots, identical host-bound
// enhancements and stock must be demonstrated by the actual two receipts.
export function distinctReceipts(rows) {
  const available = new Map(rows.map((r) => [r.key, r]));
  assert.equal(available.size, rows.length);
  return rows.filter((r) => {
    const other = available.get(reverse(r.key));
    assert.ok(other && other.cost === r.cost);
    if (other === r) return true;
    assert.deepEqual(other.auctions, r.auctions.slice().reverse());
    return r.key.localeCompare(other.key) < 0;
  });
}
export function checkSwaps(scores) {
  let tested = 0,
    unequal = 0,
    maxDelta = 0;
  for (const [k, s] of scores) {
    if (k >= reverse(k)) continue;
    const mirror = scores.get(reverse(k));
    assert.ok(mirror);
    tested++;
    if (mirror.dps !== s.dps || mirror.dpsError !== s.dpsError) unequal++;
    maxDelta = Math.max(maxDelta, Math.abs(mirror.dps - s.dps));
  }
  return { tested, unequal, maxDelta };
}
export function screenUpgrades(plan, screen) {
  return plan.markets.map(({ realm, rows, offers }) => {
    const engine = "SimulationCraft 1210-01 · 18428cd";
    const byId = new Map(
      offers.flatMap((o) =>
        ["FINGER_1", "FINGER_2"].map((slotType) => {
          const id = [o.auctionId, slotType, o.variantKey].join(":");
          return [id, { ...o, id, candidate: { ...o.candidate, slotType } }];
        }),
      ),
    );
    const physical = rows.slice().sort((a, b) => a.cost - b.cost);
    const production = marketDpsShortlist(ringPurchaseIdentity(byId, engine, plan.input.spec, true, 90));
    const legacy = marketDpsShortlist();
    let next = 0;
    const unique = distinctReceipts(rows)
      .map((r) => ({
        ...r,
        scores: [screen.get(r.key)],
      }))
      .sort((a, b) => a.cost - b.cost);
    let i = 0;
    const shortlist = marketDpsShortlist(),
      prefixes = [];
    contenderBand(unique, (band, cost) => {
      while (i < unique.length && unique[i].cost <= cost) {
        const r = unique[i++];
        shortlist.offer(r.configuration, () => ({ ...r, simulation: r.scores[0] }), r.scores[0]);
      }
      while (next < physical.length && physical[next].cost <= cost) {
        const r = physical[next++],
          simulation = { ...screen.get(r.key), engine, iterations: 100 };
        assert.ok(r.optionIds.every((id) => byId.has(id)));
        for (const target of [production, legacy])
          target.offer(r.configuration, () => ({ ...r, simulation }), simulation);
      }
      // Canonicalize only after the actual slot-specific shortlist is fixed.
      const canonical = (target) => [
        ...new Set(target.best.map((r) => [r.key, reverse(r.key)].sort((a, b) => a.localeCompare(b))[0])),
      ];
      prefixes.push({
        cost,
        band,
        short: shortlist.best.map((r) => r.key),
        production: canonical(production),
        legacy: canonical(legacy),
      });
    });
    return { realm, unique, prefixes };
  });
}
export function gradeUpgrades(scenarios, full) {
  const required = new Set(["+"]),
    checked = new Set(["+"]);
  const results = scenarios.map(({ realm, unique, prefixes }) => {
    let direct = 0,
      productionHits = 0,
      legacyHits = 0,
      guarded = 0,
      last,
      loss = 0;
    const index = new Map(unique.map((r) => [r.key, r]));
    for (const p of prefixes) {
      const all = unique
        .filter((r) => r.cost <= p.cost)
        .sort(order(full))
        .slice(0, 5);
      const rank = (keys) =>
        keys
          .map((k) => index.get(k))
          .sort(order(full))
          .slice(0, 5);
      const group = rank(p.band),
        short = rank(p.short);
      if (all[0].key === short[0].key) direct++;
      if (all[0].key === group[0].key) guarded++;
      loss = Math.max(loss, (100 * (full.get(all[0].key).dps - full.get(group[0].key).dps)) / full.get("+").dps);
      const production = rank(p.production),
        legacy = rank(p.legacy);
      if (production[0].key === all[0].key) productionHits++;
      if (legacy[0].key === all[0].key) legacyHits++;
      last = { all, group, short, production, legacy };
    }
    for (const k of prefixes.at(-1).band) checked.add(k);
    for (const rows of Object.values(last)) for (const r of rows) required.add(r.key);
    return {
      realm,
      receipts: unique.length,
      thresholds: prefixes.length,
      direct,
      productionHits,
      legacyHits,
      guarded,
      loss,
      band: prefixes.at(-1).band.length,
      ...last,
    };
  });
  return { results, keys: [...required].sort(), checked: checked.size };
}
export function finishUpgrades(ranking, confirmed) {
  return ranking.results.map(({ all, group, short, production, legacy, ...stats }) => {
    const winner = (rows) => {
      const [a, b] = [{ key: "+", cost: 0 }, ...rows].sort(order(confirmed));
      const best = confirmed.get(a.key),
        second = confirmed.get(b.key);
      return {
        key: a.key,
        cost: a.cost,
        auctions: a.auctions,
        dps: best.dps,
        clear: best.dps - second.dps > 3.6 * Math.hypot(best.dpsError, second.dpsError),
      };
    };
    const reference = winner(all);
    const union = winner([
      ...new Map([...all, ...group, ...short, ...production, ...legacy].map((r) => [r.key, r])).values(),
    ]);
    const gap = (rows) => (100 * (union.dps - winner(rows).dps)) / union.dps;
    return {
      ...stats,
      reference,
      union,
      gapToUnion: {
        reference: gap(all),
        production: gap(production),
        guarded: gap(group),
        legacy: gap(legacy),
        direct: gap(short),
      },
      guardedMatch: winner(group).key === reference.key,
      directMatch: winner(short).key === reference.key,
      productionMatch: winner(production).key === reference.key,
      productionGapPct: (100 * (reference.dps - winner(production).dps)) / reference.dps,
      legacyMatch: winner(legacy).key === reference.key,
      distinct: [legacy.length, production.length, short.length],
    };
  });
}
// A noisy native screen compared with the separate 750-iteration seed.
// These are diagnostics for the fallback, never autonomous Rust accuracy.
export function screenError(screen, full) {
  const base = screen.get("+").dps,
    ref = full.get("+").dps;
  let maxPct = 0,
    total = 0,
    above = 0,
    n = 0;
  for (const [k, v] of screen) {
    if (k === "+" || k > reverse(k)) continue;
    const target = full.get(k).dps;
    const pct = Math.abs(v.dps / target - 1) * 100;
    maxPct = Math.max(maxPct, pct);
    if (pct > 0.5) above++;
    total += Math.abs(v.dps / base - target / ref) * 100;
    n++;
  }
  assert.ok(n > 0);
  return { n, maxPct, above, gainMaePP: total / n };
}
export function trial(plan, dir) {
  const screen = loadScores(dir, plan.input, "screen");
  const scenarios = screenUpgrades(plan, screen);
  const full = loadScores(dir, plan.input, "full");
  const swaps = [screen, full].map(checkSwaps);
  assert.ok(swaps.every((r) => r.unequal === 0));
  const ranking = gradeUpgrades(scenarios, full);
  return { swaps, ranking, error: screenError(screen, full) };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const region = readMarket();
  for (const spec of [251, 72]) {
    const plan = upgradePlan(region, spec);
    const { ranking, swaps, error } = trial(plan, archive);
    console.log({ spec, swaps, error, checked: ranking.checked, confirm: ranking.keys.length });
    if (process.argv[2] === "prepare")
      writeFileSync(join(archive, "upgrades-" + spec + ".keys.json"), JSON.stringify(ranking.keys));
    else
      console.log(
        JSON.stringify(finishUpgrades(ranking, loadScores(archive, plan.input, "confirm", ranking.keys))),
      );
  }
}
