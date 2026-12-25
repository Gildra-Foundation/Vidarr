import { execFileSync } from "node:child_process";
import assert from "node:assert/strict";
import { fileURLToPath, pathToFileURL } from "node:url";
import { readMarket } from "./replay-auction-region.mjs";
import { ringPlan } from "./replay-auction-rings.mjs";
import { measurements, screenRings, rankRings } from "./replay-auction-ring-combat.mjs";

const exe = fileURLToPath(
  new URL("../../../standalone/retail-formulas/target/release/examples/response", import.meta.url),
);
// Score independent changes relative to the same control. An equipped
// single retains the other original ring, an empty single leaves it blank.
export function projectRings(plan, measure) {
  const observations = new Map();
  function single(k) {
    if (!observations.has(k)) observations.set(k, measure(k));
    return observations.get(k).dps;
  }
  const pairs = plan.input.pairs.filter((k) => k.split("+").every(Boolean));
  const start = performance.now();
  const projected = ["", "empty"].map((original) => {
    const control = original + "+" + original;
    const base = single(control);
    const input =
      [
        base,
        ...pairs.map((k) => {
          const [a, b] = k.split("+");
          return [single(a + "+" + original), single(original + "+" + b), base].join(" ");
        }),
      ].join("\n") + "\n";
    const scores = execFileSync(exe, [], { input, encoding: "utf8" }).trim().split("\n").map(Number);
    assert.equal(scores.length, pairs.length);
    assert.ok(scores.every((v) => Number.isFinite(v) && v > 0));
    return new Map(pairs.map((k, i) => [k, { dps: scores[i] }]));
  });
  const rustMs = performance.now() - start;
  for (const k of plan.input.pairs) {
    const [a, b] = k.split("+");
    if (!a || !b) {
      single(k);
      single((a || "empty") + "+" + (b || "empty"));
    }
  }
  const scenarios = screenRings(plan, new Map([...observations, ...projected[0]]));
  const empty = screenRings(plan, new Map([...observations, ...projected[1]]));
  return {
    observed: observations.size,
    rustMs,
    projected,
    scenarios: scenarios.map((s, i) => (s.control === "+" ? s : empty[i])),
  };
}
export function auditProjection(plan, screen, oracle) {
  const { observed, rustMs, projected, scenarios } = projectRings(plan, (k) => screen.get(k));
  const { results, checked } = rankRings(scenarios, oracle);
  const quality = projected.map((estimates, i) => {
    const control = i ? "empty+empty" : "+";
    const base = screen.get(control).dps,
      reference = oracle.get(control).dps;
    let max = 0,
      over = 0,
      mae = 0;
    for (const [key, { dps }] of estimates) {
      const actual = oracle.get(key).dps;
      const error = 100 * Math.abs(dps / actual - 1);
      if (error > 0.5) over++;
      max = Math.max(max, error);
      mae += 100 * Math.abs(dps / base - actual / reference);
    }
    const rows = results.filter((s) => s.control === control);
    const sum = (k) => rows.reduce((n, r) => n + r[k], 0);
    return {
      control,
      n: estimates.size,
      max,
      over,
      mae: mae / estimates.size,
      direct: sum("direct"),
      guarded: sum("guarded"),
      thresholds: sum("thresholds"),
    };
  });
  return { observed, rustMs, quality, checked };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const dir = process.env.GILDRA_REGION_REPLAY;
  const plan = ringPlan(readMarket(), dir);
  console.log(auditProjection(plan, measurements(dir, plan, "screen"), measurements(dir, plan, "full")));
}
