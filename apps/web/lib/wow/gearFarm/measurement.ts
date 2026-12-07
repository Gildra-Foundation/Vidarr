import "server-only";
import { createHash } from "node:crypto";
import type { FarmSimulation } from "./confirmation";
import type { GearPlanSimulation } from "../auctionGearTypes";

// A fresh baseline pins the native engine for every run. The cache stores
// measurements by content digest only, never profiles, tokens or market prices.
const cache = new Map<string, { until: number; value: GearPlanSimulation }>();
export function farmMeasurements(scope: string, run: FarmSimulation) {
  let engine = "", hits = 0, executions = 0;
  const pending = new Map<string, Promise<GearPlanSimulation>>();
  const simulate: FarmSimulation = async (prepared, signal) => {
    signal.throwIfAborted();
    const key = createHash("sha256").update(JSON.stringify([scope, engine, prepared])).digest("hex");
    if (engine) {
      const entry = cache.get(key);
      if (entry && entry.until > Date.now()) { hits++; return entry.value; }
      const inflight = pending.get(key);
      if (inflight) { hits++; return inflight; }
    }
    const pinned = engine;
    executions++;
    const task = run(prepared, signal).then(value => {
      signal.throwIfAborted();
      if (pinned && pinned !== value.engine) throw new Error("simulation_version_changed");
      engine = value.engine;
      if (pinned && value.confidence === 95 && value.iterations > 0 && value.dps > 0 && value.dpsError >= 0 &&
          Number.isFinite(value.dps) && Number.isFinite(value.dpsError)) {
        cache.set(key, { until: Date.now() + 300_000, value });
        if (cache.size > 2048) cache.delete(cache.keys().next().value!);
      }
      return value;
    }).finally(() => pending.delete(key));
    pending.set(key, task);
    return task;
  };
  return { simulate, stats: () => ({ cacheHits: hits, executions }) };
}
