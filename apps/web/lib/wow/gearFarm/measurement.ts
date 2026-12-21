import "server-only";
import { farmArchive } from "./archive";
import { createHash } from "node:crypto";
import type { FarmSimulation } from "./confirmation";
import type { GearPlanSimulation } from "../auctionGearTypes";

// A fresh baseline pins the native engine for every run. The cache stores
// measurements by content digest only, never profiles, tokens or market prices.
const cache = new Map<string, { until: number; value: GearPlanSimulation }>();
export function farmMeasurements(scope: string, run: FarmSimulation, verifiedEngine = "") {
  const disk = farmArchive("measurements:" + scope);
  const records = new Map<string,{until:number;value:GearPlanSimulation}>();
  const entries = disk?.read();
  if (Array.isArray(entries)) for (const [k,v] of entries) if (v.until > Date.now()) records.set(k,v);
  let engine = verifiedEngine, hits = 0, executions = 0;
  const pending = new Map<string, Promise<GearPlanSimulation>>();
  const keyOf = (prepared:Parameters<FarmSimulation>[0]) => createHash("sha256").update(JSON.stringify([scope, engine, prepared])).digest("hex");
  const cached = (prepared:Parameters<FarmSimulation>[0]) => {
    const key = keyOf(prepared);
    return !!engine && ((cache.get(key) ?? records.get(key))?.until ?? 0) > Date.now();
  };
  const simulate: FarmSimulation = async (prepared, signal) => {
    signal.throwIfAborted();
    const key = keyOf(prepared);
    if (engine) {
      const entry = cache.get(key) ?? records.get(key);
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
        const entry = { until: Date.now() + 86400000, value };
        cache.set(key, entry);
        records.set(key,entry);
        if (records.size > 4096) records.delete(records.keys().next().value!);
        if (executions % 16 === 0) disk?.save([...records]);
        if (cache.size > 2048) cache.delete(cache.keys().next().value!);
      }
      return value;
    }).finally(() => pending.delete(key));
    pending.set(key, task);
    return task;
  };
  return { simulate, cached, stats: () => { if (records.size) disk?.save([...records]); return { cacheHits: hits, executions }; } };
}

const controls=new Map<string,{until:number;sample:GearPlanSimulation}>();
// A weight probe depends on the equipped profile and encounter, not the
// candidates. Still run an unweighted baseline and reject any drift.
export async function weightedControl(scope:string, run:(weights:boolean)=>Promise<GearPlanSimulation>) {
  const prior=controls.get(scope);
  if(prior && prior.until>Date.now()) {
    const value=await run(false);
    const old=prior.sample;
    if(value.engine===old.engine && value.iterations===old.iterations && value.dps===old.dps &&
       value.dpsError===old.dpsError && value.confidence===old.confidence)
      return {...value,auctionWeightsV1:structuredClone(old.auctionWeightsV1)};
  }
  const sample=await run(true);
  if(sample.auctionWeightsV1) {
    controls.set(scope,{sample:structuredClone(sample),until:Date.now()+600_000});
    if(controls.size>64) controls.delete(controls.keys().next().value!);
  }
  return sample;
}
