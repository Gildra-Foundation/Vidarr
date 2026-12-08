import {roleEngine} from "./roleEngine";
import type {TankTrial} from "./tank";

// We only have marginal errors. The sum bounds the standard error of
// the difference for any correlation between the two runs.
export function compareTankDamage({before,after}:TankTrial) {
  if(before.deaths||after.deaths)return {kind:"deaths"} as const;
  if(before.profile!==after.profile||before.samples!==after.samples||before.samples<2||
    [before.dtpsStandardError,after.dtpsStandardError,before.dtps,after.dtps].some(x=>!Number.isFinite(x)||x<0))
    return {kind:"unknown"} as const;
  const delta=after.dtps-before.dtps;
  const margin=1.96*(before.dtpsStandardError+after.dtpsStandardError);
  const kind=Math.abs(delta)<=margin?"uncertain":delta<0?"lower":"higher";
  return {kind,delta,margin} as const;
}

// A positive EHP change alone is insufficient to suggest a dungeon.
export function tankRouteEligible(trials?:TankTrial[]) {
  return trials?.length===2&&["melee","magic"].every(profile=>trials.some(t=>{
    if(t.engine!==roleEngine||t.before.profile!==profile||t.before.deaths!==0||t.after.deaths!==0||
      t.before.samples!==trials[0].before.samples||![99,749].includes(t.before.samples))return false;
    const {kind}=compareTankDamage(t);
    return kind==="lower"||kind==="uncertain";
  }));
}
