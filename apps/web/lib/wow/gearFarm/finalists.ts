import {boundedMap} from "../gear/boundedMap";
import type {GearPlanSimulation} from "../auctionGearPlanner";
import type {FarmSimulation} from "./confirmation";
import {describeFarmSet, selectFarmPlans, type FarmFinalist} from "./loadouts";
import type {GearFarmSettings} from "./types";

/** Rerank all displayed objectives against one high precision baseline.
 * Preserve the original selections, including exact enhancements and prices. */
export async function verifyFinalists(pool:FarmFinalist[], settings:GearFarmSettings, baseline:GearPlanSimulation,
  prepared:WeakMap<GearPlanSimulation,Parameters<FarmSimulation>[0]>, simulate:FarmSimulation, signal:AbortSignal) {
  const leaders = selectFarmPlans(pool,settings).finalists ?? [];
  // A noisy 100-iteration ranking can promote a partial set over the full
  // combination. Retest up to two plausible challengers with the same policy.
  // Overlap is a screening heuristic only, never a significance claim.
  const sorted = pool.slice().sort((a,b)=>b.plan.dps-a.plan.dps);
  const lower = sorted[0] ? sorted[0].plan.dps-sorted[0].measurement.dpsError : Infinity;
  const close = sorted.filter(row=>!leaders.includes(row) && row.plan.dps+row.measurement.dpsError>=Math.max(lower,baseline.dps-baseline.dpsError));
  if (close.length) {
    const broadest = close.reduce((best,row)=>row.options.length>best.options.length?row:best);
    leaders.push(broadest);
    const next = close.find(row=>row!==broadest && row.options.length===broadest.options.length) ?? close.find(row=>row!==broadest);
    if(next)leaders.push(next);
  }
  if (!leaders.length) return {pool,baseline};
  async function replay(original:GearPlanSimulation) {
    const input=prepared.get(original);
    if (!input) throw new Error("invalid_simulation_result");
    const result=await simulate(input,signal);
    if (result.engine!==baseline.engine || result.iterations!==750 || result.confidence!==95 ||
      !(result.dps>0) || !Number.isFinite(result.dps) || !Number.isFinite(result.dpsError) || result.dpsError<0)
      throw new Error("invalid_simulation_result");
    prepared.set(result,input);
    return result;
  }
  const control=await replay(baseline);
  const tested=await boundedMap(leaders,2,signal,async row=>{
    const measurement=await replay(row.measurement);
    const plan={...row.plan,...describeFarmSet(row.options,row.plan.costCopper,control,measurement)};
    if (row.options.length===1 && !row.plan.consumables?.length) {
      Object.assign(row.options[0].target,{deltaDps:plan.deltaDps,deltaPercent:plan.deltaPercent,marginPercent:plan.marginPercent,
        verification:plan.deltaDps>0 && plan.deltaPercent>plan.marginPercent ? "simulated" : "not_upgrade"});
    }
    return {...row,measurement,plan};
  });
  return {pool:tested,baseline:control};
}
