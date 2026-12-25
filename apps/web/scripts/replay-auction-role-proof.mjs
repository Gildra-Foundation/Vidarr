import assert from "node:assert/strict";
import { hash } from "node:crypto";

export function measurements(actual, phase, input) {
  assert.ok(["full", "confirm"].includes(phase));
  assert.equal(actual.sha256, hash("sha256", JSON.stringify(input)));
  assert.deepEqual(
    Object.keys(actual.scores).sort(),
    input.requests.map((r) => r.key),
  );
  return new Map(
    Object.entries(actual.scores).map(([key, v]) => {
      assert.equal(v.engine, "SimulationCraft 1210-01 · 18428cd");
      assert.equal(v.iterations, phase === "full" ? 750 : 2000);
      assert.equal(v.confidence, 95);
      assert.ok(Number.isFinite(v.dpsMean) && v.dpsMean > 0 && Number.isFinite(v.dpsError) && v.dpsError >= 0);
      return [
        key,
        { dps: v.dpsMean, dpsError: v.dpsError, ...(v.simcModelWarningV1 ? { simcModelWarningV1: true } : {}) },
      ];
    }),
  );
}

// The service may already have decided after 750 iterations. Independently
// require separation from every other finalist in the fresh 2,000-run pass.
// Only an already proven slot swap can share the same shopping list.
export function confirmedReceipt(key, keys, scores, reasons) {
  const winner = scores.get(key);
  assert.ok(key !== "+" && keys.includes(key) && keys.includes("+"));
  const mirror = key.split("+").reverse().join("+");
  return keys.every((other) => {
    if (other === key) return true;
    const score = scores.get(other);
    if (
      other === mirror &&
      key.split("+").every(Boolean) &&
      reasons.includes("trinket_order_unresolved") &&
      !score.simcModelWarningV1 &&
      !winner.simcModelWarningV1
    ) {
      const base = scores.get("+");
      return !base.simcModelWarningV1 && score.dps - base.dps > 3.6 * Math.hypot(score.dpsError, base.dpsError);
    }
    return winner.dps - score.dps > 3.6 * Math.hypot(winner.dpsError, score.dpsError);
  });
}
