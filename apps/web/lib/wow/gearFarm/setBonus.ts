import type {GearPlanSimulation} from "../auctionGearTypes";
import type {FarmFinalist} from "./loadouts";
import type {FarmSimulation} from "./confirmation";
import type {FarmSeason} from "./season";
import {catalystOutputs} from "./resources";

export function tierId(data:FarmSeason,classId:number) {
  const ids=new Set([...catalystOutputs(data,classId).values()].map(id=>data.items.get(id)?.itemSetId));
  return ids.size===1?[...ids][0]:undefined;
}

export function thresholds(id:number,equipment:Record<string,unknown>,options:FarmFinalist["options"]) {
  const worn=(equipment.equipped_items??[]) as {slot?:{type:string};set?:{item_set?:{id:number}}}[];
  const slots=new Set(worn.flatMap(e=>e.slot?.type&&e.set?.item_set?.id===id?[e.slot.type]:[]));
  const before=slots.size;
  for(const {candidate:c} of options) {
    slots.delete(c.slotType);
    if(c.constraints.setId===id)slots.add(c.slotType);
  }
  const after=slots.size;
  const crossed=[2,4].filter(n=>(before>=n)!==(after>=n));
  return crossed.length?{id,before,after,crossed}:undefined;
}

// Difference of differences. Both loadouts keep their actual stats and APL.
// Summing the four error bounds avoids assuming independent simulations.
export function isolatedEffect(base:GearPlanSimulation,trial:GearPlanSimulation,baseOff:GearPlanSimulation,trialOff:GearPlanSimulation) {
  const runs=[base,trial,baseOff,trialOff];
  if(!base.engine.startsWith("SimulationCraft")||runs.some(r=>r.engine!==base.engine||r.iterations!==base.iterations||
    r.confidence!==95||!Number.isFinite(r.dps)||r.dps<=0||!Number.isFinite(r.dpsError)||r.dpsError<0))
    throw new Error("invalid_simulation_result");
  return {delta:(trial.dps-base.dps)-(trialOff.dps-baseOff.dps),margin:runs.reduce((n,r)=>n+r.dpsError,0),
    before:base.dps-baseOff.dps,after:trial.dps-trialOff.dps};
}

export async function measureTier(id:number,equipment:Record<string,unknown>,baseline:GearPlanSimulation,
  rows:FarmFinalist[],inputs:WeakMap<GearPlanSimulation,Parameters<FarmSimulation>[0]>,control:FarmSimulation,signal:AbortSignal) {
  let baseOff:GearPlanSimulation|undefined;
  for(const row of rows) {
    const change=thresholds(id,equipment,row.options);
    if(!change)continue;
    row.plan.tier=change;
    const trial=inputs.get(row.measurement);
    if(!trial)continue;
    try {
      baseOff??=await control({equipment,changes:[],removedSlots:[]},signal);
      const trialOff=await control(trial,signal);
      row.plan.tier.effect=isolatedEffect(baseline,row.measurement,baseOff,trialOff);
    } catch {signal.throwIfAborted();}
  }
}
