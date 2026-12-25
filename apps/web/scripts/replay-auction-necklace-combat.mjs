import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { archive, readMarket } from "./replay-auction-region.mjs";
import { auditNecks, counts, necklaces } from "./replay-auction-necklaces.mjs";
import {
  measurements,
  loadRegionScores,
  rankRegion,
  confirmRegion,
  decisions,
} from "./replay-auction-region-combat.mjs";
const read = (dir, name) => JSON.parse(readFileSync(join(dir, name + ".json")));
const gems = [240971, 240983];
function choices(native) {
  if (native.itemLevel < 80 || !native.enhancements.socketCount) return [0];
  assert.deepEqual(native.enhancements.socketColors, [14, 0, 0]);
  return [0, ...gems];
}

// Level-only evidence cannot establish the applied stat budget. Keep these out
// of candidate and receipt generation, including when their measured DPS wins.
export function checkScaling(input, variants, scaling) {
  assert.equal(scaling.sha256, input.sha256);
  assert.deepEqual(scaling.versions, ["12.1.0.69587", "12.1.5.70783"]);
  const levels = new Map();
  for (const { key, change } of input.variants) {
    if (change.itemId !== 271638) continue;
    const rows = change.bonusIds.flatMap((id) => scaling.bonuses[id]);
    const settings = rows.filter(([kind]) => kind === 49);
    assert.equal(settings.length, 1);
    const level = scaling.configs[settings[0][1]];
    assert.ok(Number.isSafeInteger(level) && level > 0);
    assert.equal(variants.get(key).itemLevel, level);
    levels.set(key, level);
  }
  return levels;
}
export function loadNecks(region, dir = archive, scaled = true) {
  const { input, variants, candidates, lots } = auditNecks(region, dir, scaled);
  const levels = checkScaling(input, variants, read(dir, "neck.scaling"));
  const previous = loadRegionScores(region);
  const { scores } = previous;
  for (const [key, v] of previous.variants) assert.deepEqual(variants.get(key), v);
  const data = read(dir, "neck.combat");
  assert.equal(data.sha256, input.sha256);
  assert.deepEqual(data.variants, [...variants.values()]);
  const pending = new Set();
  for (const [key, v] of variants)
    if (!previous.variants.has(key)) for (const gem of choices(v)) pending.add(key + "/" + gem);
  const failures = new Set();
  for (const { key, gem, scores: raw, error } of data.results) {
    const id = key + "/" + gem;
    assert.ok(pending.delete(id) && !scores.has(id));
    if (error || raw.some((x) => x.simcModelWarningV1)) {
      failures.add(key);
      continue;
    }
    scores.set(id, measurements(raw));
  }
  assert.equal(pending.size, 0);
  for (const lot of lots)
    if (failures.has(lot.key) && lot.reason === "admitted") {
      candidates.delete(lot.key);
      lot.reason = "simulation_unverified";
    }
  return {
    sha256: input.sha256,
    itemIds: necklaces(region),
    lots,
    levels,
    variants,
    candidates,
    scores,
    failures,
  };
}
export function sensitivity(model, summary) {
  return summary.map(({ realm, ranks }) => {
    const samples = model.lots.filter((l) => l.realm === realm && model.levels.has(l.key));
    const scores = samples
      .flatMap((l) =>
        choices(model.variants.get(l.key)).map((gem) => model.scores.get(l.key + "/" + gem)?.[1].dps),
      )
      .filter(Number.isFinite);
    const peak = scores.length ? Math.max(...scores) : null;
    return {
      realm,
      lots: samples.length,
      peak,
      delta: peak === null ? null : ranks.map((r) => peak - Math.max(r.baseline, r.winner?.dps ?? 0)),
    };
  });
}
export async function replayNecks(region, dir = archive, prepare = false, scaled = true, independent = false) {
  const model = loadNecks(region, dir, scaled);
  const start = performance.now();
  const summary = rankRegion(region, model);
  const rankMs = performance.now() - start;
  const result = {
    summary,
    counts: counts(model.lots),
    scores: model.scores.size,
    failures: model.failures.size,
    sensitivity: sensitivity(model, summary),
    rankMs,
  };
  if (prepare) {
    const requested = [
      ...new Set(summary.flatMap((r) => r.ranks.flatMap((row) => [row.mode + "/0", ...row.shortlist]))),
    ].sort();
    writeFileSync(join(dir, "finalists.json"), JSON.stringify(requested), { mode: 0o600 });
  } else {
    const confirmation = read(dir, scaled && dir === archive ? "neck.scaled.confirm" : "neck.confirm");
    result.confirmation = confirmRegion(region, summary, confirmation, model);
    result.decisions = await decisions(region, summary, confirmation, model);
    if (independent)
      result.independent = confirmRegion(region, summary, read(dir, "neck.independent.confirm"), model, 10000);
  }
  return result;
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const start = performance.now();
  const result = await replayNecks(
    readMarket(),
    process.argv[2] ?? archive,
    process.argv[3] === "prepare",
    true,
    process.argv[3] === "independent",
  );
  console.log(
    JSON.stringify({ ...result, ms: performance.now() - start, peakKiB: process.resourceUsage().maxRSS }),
  );
}
