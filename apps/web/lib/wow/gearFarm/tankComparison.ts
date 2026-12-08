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
