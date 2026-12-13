import { compareGearSimulationResults } from "../gearSimulation";
import type { GearPlanSimulation } from "../auctionGearPlanner";
import type { FarmSimulation } from "./confirmation";
import type { FarmFinalist } from "./loadouts";
import type { GearFarmSettings } from "./types";
import type { farmMeasurements } from "./measurement";

type Prepared=Parameters<FarmSimulation>[0];
export async function compareEncounters(
  rows:FarmFinalist[], prepared:WeakMap<GearPlanSimulation,Prepared>, baseline:GearPlanSimulation,
  selected:GearFarmSettings["scenario"], create:(scenario:"single-target"|"aoe")=>ReturnType<typeof farmMeasurements>,
  signal:AbortSignal,
) {
  let executions=0, cacheHits=0;
  const base=prepared.get(baseline);
  if (!base || !rows.length) return {executions,cacheHits};
  for (const scenario of ["single-target","aoe"] as const) {
    const same=(selected??"single-target")===scenario;
    const run=same?undefined:create(scenario);
    try {
      const control=run?await run.simulate(base,signal):baseline;
      if (control.engine!==baseline.engine || control.confidence!==95 || !(control.dps>0)) continue;
      for(const row of rows) {
        const input=prepared.get(row.measurement);
        if (!input) continue;
        const test=run?await run.simulate(input,signal):row.measurement;
        if(test.engine!==control.engine || test.iterations!==control.iterations || test.confidence!==95 || !(test.dps>0))continue;
        const diff=compareGearSimulationResults(control,test);
        row.plan.comparisons??={};
        row.plan.comparisons[scenario]={deltaDps:diff.deltaDps,percent:diff.deltaPercent,significant:diff.uncertainty.significant};
      }
    } catch {signal.throwIfAborted();}
    if (run) {const stats=run.stats();executions+=stats.executions;cacheHits+=stats.cacheHits;}
  }
  return {executions,cacheHits};
}
