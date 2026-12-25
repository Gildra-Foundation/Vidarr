import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";
import { readMarket } from "./replay-auction-region.mjs";
import { rankRegion, rowsFor } from "./replay-auction-region-combat.mjs";
import { loadNecks } from "./replay-auction-necklace-combat.mjs";

const names = ["crit_rating", "haste_rating", "mastery_rating", "versatility_rating"];
const exe = fileURLToPath(
  new URL("../../../standalone/retail-formulas/target/release/examples/socket_response", import.meta.url),
);
// Offline only. Keep the 750-iteration side immutable for the exhaustive oracle.
// Probe coverage depends exclusively on stat envelopes, never measured winners.
export function projectionPlan(model) {
  const rows = [];
  for (const key of model.candidates.keys()) {
    const v = model.variants.get(key);
    if (
      !v.nativeNoItemEffects ||
      v.setId ||
      Object.keys(v.stats).some((k) => !names.includes(k) && k !== "stamina")
    )
      continue;
    const stats = names.map((n) => v.stats[n] ?? 0);
    if (!stats.every((n) => Number.isSafeInteger(n) && n >= 0) || !stats.some(Boolean)) continue;
    rows.push({ key, stats, total: stats.reduce((a, b) => a + b) });
  }
  const probes = new Set();
  for (const fn of [...names.map((_, i) => (r) => r.stats[i]), (r) => r.total]) {
    probes.add(rows.reduce((a, b) => (fn(a) >= fn(b) ? a : b)));
  }
  const predicted = new Set(rows.filter((r) => !probes.has(r)).map((r) => r.key + "/0"));
  for (const { key } of rows) {
    const v = model.variants.get(key);
    if (v.itemLevel >= 80 && v.enhancements.socketCount > 0) {
      for (const gem of [240971, 240983]) predicted.add(key + "/" + gem);
    }
  }
  return { rows, probes, predicted };
}

export function projectNecks({ rows, probes, predicted }, score) {
  const bare = score("empty/0");
  const input =
    [
      ...[...probes].map((r) => [...r.stats, bare, score(r.key + "/0")].join(" ")),
      "fit",
      ...rows.map((r) => [...r.stats, bare].join(" ")),
    ].join("\n") + "\n";
  const start = performance.now();
  const projected = execFileSync(exe, [], { input, encoding: "utf8" }).trim().split("\n").map(Number);
  const rustMs = performance.now() - start;
  assert.equal(projected.length, rows.length);
  const estimates = new Map();
  for (const [i, row] of rows.entries()) {
    for (const gem of [0, 240971, 240983]) {
      const id = row.key + "/" + gem;
      if (!predicted.has(id)) continue;
      const estimate = projected[i] * (gem ? score("equipped/" + gem) / score("equipped/0") : 1);
      assert.ok(Number.isFinite(estimate) && estimate > 0);
      estimates.set(id, { dps: estimate });
    }
  }
  assert.equal(estimates.size, predicted.size);
  return { estimates, rustMs };
}
export function projectionErrors(estimates, score, oracle) {
  return [...estimates].map(([id, { dps: estimate }]) => {
    const actual = oracle(id);
    const gain = (mode) => 100 * Math.abs(estimate / score(mode + "/0") - actual / oracle(mode + "/0"));
    return { id, error: 100 * Math.abs(estimate / actual - 1), empty: gain("empty"), equipped: gain("equipped") };
  });
}

export function competitiveNecks(region, model, scores, projectedIds) {
  const active = new Set(["empty/0", "equipped/0"]);
  const retry = new Set();
  for (const market of region.realms.values()) {
    const sorted = rowsFor(market, region.prices, { ...model, scores })
      .filter((r) => r.auction)
      .sort((a, b) => a.cost - b.cost);
    let best = 0;
    for (const row of sorted) {
      const id = row.configuration.key;
      active.add(id);
      // A purchase that cannot compete on entry will face at least the same
      // alternatives at every higher budget. Ignore owned gems for empty slots.
      best = Math.max(best, row.scores[0].dps);
      if (projectedIds.has(id) && row.scores[0].dps >= best * 0.995) retry.add(id);
    }
  }
  for (const gem of [240971, 240983]) active.add("equipped/" + gem);
  return { active, retry };
}

export function neckResponse(region, model) {
  const plan = projectionPlan(model);
  const { rows, probes } = plan;
  const score = (id) => model.scores.get(id)[0].dps;
  const { estimates, rustMs } = projectNecks(plan, score);
  const scores = new Map(model.scores);
  for (const [id, value] of estimates) scores.set(id, [value, model.scores.get(id)[1]]);
  const errors = projectionErrors(estimates, score, (id) => model.scores.get(id)[1].dps);
  const rank = (scores) =>
    rankRegion(region, { ...model, scores }).flatMap((s) =>
      s.ranks.map(({ mode, thresholds, hits, first, worstLoss }) => ({
        realm: s.realm,
        mode,
        thresholds,
        hits,
        first,
        worstLoss,
      })),
    );
  const ranks = rank(scores);
  const projectedIds = new Set(errors.map((e) => e.id));
  const { active, retry } = competitiveNecks(region, model, scores, projectedIds);
  assert.ok(errors.every((e) => active.has(e.id)));
  const refined = new Map(scores);
  for (const id of retry) refined.set(id, model.scores.get(id));
  const remaining = errors.filter((e) => !retry.has(e.id));
  const mae = (k) => errors.reduce((sum, r) => sum + r[k], 0) / errors.length;
  return {
    rows: rows.length,
    probes: probes.size,
    estimated: errors.length,
    native: active.size - errors.length,
    retried: retry.size,
    refined: rank(refined),
    remaining: remaining.length,
    remainingMax: Math.max(...remaining.map((e) => e.error)),
    max: Math.max(...errors.map((e) => e.error)),
    over: errors.filter((e) => e.error > 0.5).length,
    maeEmpty: mae("empty"),
    maeEquipped: mae("equipped"),
    ranks,
    rustMs,
  };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const region = readMarket();
  console.log(JSON.stringify(neckResponse(region, loadNecks(region))));
}
