import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { readMarket } from "./replay-auction-region.mjs";
import { coldModel, hybrid, stage, paired, auditBands } from "./replay-auction-cold.mjs";
import { projectionPlan, projectNecks, projectionErrors } from "./replay-auction-neck-response.mjs";
import { rankRegion } from "./replay-auction-region-combat.mjs";

// A second fit uses only already available 100-iteration observations.
// Give each host one vote, regardless of how many gems were rechecked.
// Remove the measured gem factor before pooling socketed observations.
export function refit(model, probes, retries) {
  const plan = projectionPlan(model);
  const calibration = new Map(probes);
  const hosts = new Set(plan.probes);
  for (const row of plan.rows) {
    const samples = [];
    for (const gem of [0, 240971, 240983]) {
      const result = retries.get(row.key + "/" + gem);
      if (!result) continue;
      assert.equal(result.iterations, 100);
      const factor = gem ? probes.get("equipped/0").dps / probes.get("equipped/" + gem).dps : 1;
      samples.push(result.dps * factor);
    }
    if (samples.length && !hosts.has(row)) {
      hosts.add(row);
      calibration.set(row.key + "/0", { dps: samples.reduce((a, b) => a + b) / samples.length });
    }
  }
  const predicted = new Set([...plan.predicted].filter((k) => !retries.has(k)));
  const result = projectNecks({ ...plan, probes: hosts, predicted }, (k) => calibration.get(k).dps);
  return { ...result, hosts: hosts.size };
}

export function evaluateRefit(region, model, h, oracle) {
  const { estimates, hosts, rustMs } = refit(model, h.probes, h.retries);
  const scores = new Map([...h.probes, ...estimates, ...h.retries]);
  assert.deepEqual([...scores.keys()].sort(), model.keys);
  function accuracy(values) {
    const errors = projectionErrors(
      values,
      (k) => h.probes.get(k).dps,
      (k) => oracle.get(k).dps,
    );
    const mean = (k) => errors.reduce((sum, e) => sum + e[k], 0) / errors.length;
    return {
      count: errors.length,
      max: Math.max(...errors.map((e) => e.error)),
      over: errors.filter((e) => e.error > 0.5).length,
      mae: [mean("empty"), mean("equipped")],
    };
  }
  const bands = auditBands(region, model, scores, oracle);
  const plain = rankRegion(region, { ...model, scores: paired(scores, oracle) }).flatMap((s) => s.ranks);
  const total = (rows, key) => rows.reduce((n, r) => n + r[key], 0);
  return {
    hosts,
    rustMs,
    before: accuracy(new Map([...h.estimates].filter(([id]) => estimates.has(id)))),
    after: accuracy(estimates),
    thresholds: total(plain, "thresholds"),
    plain: total(plain, "hits"),
    guarded: total(bands.results, "exact"),
    checks: bands.distinct,
  };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const region = readMarket(),
    model = coldModel(region, process.argv[2] !== "m29"),
    h = hybrid(region, model, false, true);
  console.log(evaluateRefit(region, model, h, stage(model, "oracle", model.keys, false).scores));
}
