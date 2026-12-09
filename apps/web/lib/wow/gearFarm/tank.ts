import {roleBuild,roleBuildHeader,roleEngine} from "./roleEngine";
import {rankRoleTargets,supportsRoleRoute} from "./role";
import {prepareGearLoadout} from "../gearSimulation";
import type {GearLoadoutItem} from "../gearCompatibility";
import type {FarmSimulationOption} from "./confirmation";
import type {FarmProgress} from "./types";
import type {BattleNetSimulationSnapshot} from "../battleNetCharacterDetails";

import {mixedSeeds,tankProfiles} from "./tankComparison";

type Profile=typeof tankProfiles[number];
type Reading={profile:Profile;dtps:number;dtpsStandardError:number;healing:number;absorption:number;deaths:number;samples:number};
export type TankTrial={engine:string;before:Reading;after:Reading};

export function tankReading(row:{engine:string;iterations:number;tank?:Reading;fightLengthSeconds:number},
  profile:Profile,iterations:number,engine?:string) {
  const reading=row.tank;
  if(!reading||reading.profile!==profile||row.engine!==roleEngine||
    (engine&&engine!==row.engine)||row.iterations!==iterations||row.fightLengthSeconds!==120||
    reading.samples!==iterations-1||!Number.isInteger(reading.deaths)||reading.deaths>reading.samples||
    [reading.dtps,reading.dtpsStandardError,reading.healing,reading.absorption,reading.deaths].some(n=>!Number.isFinite(n)||n<0))
    throw new Error("unverified_tank_result");
  return reading;
}

// Compare one replacement per slot in each round. Only the first eligible
// option in the original EHP order can win, even if an earlier trial failed.
async function compareTankOptions(options:FarmSimulationOption[],signal:AbortSignal,
  measure:(option:FarmSimulationOption)=>Promise<TankTrial[]>,canQualify:boolean) {
  const slots=new Map<string,FarmSimulationOption[]>();
  for(const option of options){
    const slot=option.target.slotType;
    const queue=slots.get(slot)??[];
    queue.push(option);
    slots.set(slot,queue);
  }
  for(let round=0;slots.size;round++){
    for(const [slot,queue] of slots){
      signal.throwIfAborted();
      const option=queue[round];
      const trials=await measure(option);
      signal.throwIfAborted();
      if(trials.length)option.target.tank=trials;
      if(!canQualify||round+1===queue.length||supportsRoleRoute(option.target))slots.delete(slot);
    }
  }
}

export async function measureTanks(options:FarmSimulationOption[],armory:BattleNetSimulationSnapshot,
  loadout:GearLoadoutItem[],spec:string,signal:AbortSignal,progress:(p:FarmProgress)=>void) {
  // Role searches hide the DPS precision selector. A 99-fight probe missed
  // adverse magic damage in both reference tanks, so always confirm the swap.
  // Do not carry measurements across retries, characters or engine versions.
  for(const {target} of options)delete target.tank;
  const sorted=options.filter(o=>o.target.roleGain?.metric==="stamina").sort((a,b)=>rankRoleTargets(a.target,b.target));
  if(!sorted.length)return 0;
  let executions=0,engine="";
  const total=(tankProfiles.length-1+mixedSeeds.length)*(sorted.length+1);
  const sample=async(profile:Profile,option?:FarmSimulationOption,seed?:string)=>{
    signal.throwIfAborted();
    const prepared=prepareGearLoadout({selections:option?[option]:[],equipment:armory.equipment,loadout,specId:armory.activeSpecializationId});
    if(prepared.removedSlots.length)throw new Error("extra_slot_removed");
    const expected=option?.candidate.variants.find(v=>v.key===option.variantKey)?.resolution?.engine;
    if(option&&expected!==engine)throw new Error("simulation_version_changed");
    progress({phase:"simulating",completed:executions++,total});
    const url=(process.env.ROTATION_WORKER_URL??"http://127.0.0.1:58082").replace(/\/$/,"");
    const res=await fetch(url+"/v1/wow/rotation/simulations",{method:"POST",cache:"no-store",
      headers:{"Content-Type":"application/json","X-Gildra-Tank-Profile":profile,[roleBuildHeader]:roleBuild,...(seed?{"X-Gildra-Tank-Seed":seed}:{})},
      signal:AbortSignal.any([signal,AbortSignal.timeout(50000)]),
      body:JSON.stringify({spec,scenario:"single-target",fightLengthSeconds:120,targets:1,
        precision:"auction-finalist",actionListMode:"native",
        talentLoadout:armory.activeTalentLoadout,armory:{profile:armory.profile,specializations:armory.specializations,equipment:prepared.equipment},
        ...(option?{gearChanges:prepared.changes}:{})})});
    if(!res.ok||res.headers.get(roleBuildHeader)!==roleBuild||res.headers.get("x-gildra-engine")!=="simulationcraft")throw new Error("simulation_unavailable");
    if(seed&&res.headers.get("X-Gildra-Tank-Seed")!==seed)throw new Error("unverified_tank_seed");
    const row=await res.json();
    const reading=tankReading(row,profile,750,engine);
    engine=row.engine;
    return reading;
  };
  const run=async(profile:Profile,option?:FarmSimulationOption):Promise<Reading>=>{
    if(profile!=="mixed")return sample(profile,option);
    const rows:Reading[]=[];
    for(const seed of mixedSeeds)rows.push(await sample(profile,option,seed));
    // Each independent stream has the same number of post-warmup fights.
    const mean=(key:"dtps"|"healing"|"absorption")=>rows.reduce((n,r)=>n+r[key],0)/rows.length;
    return {profile,dtps:mean("dtps"),healing:mean("healing"),absorption:mean("absorption"),
      dtpsStandardError:Math.hypot(...rows.map(r=>r.dtpsStandardError))/rows.length,
      deaths:rows.reduce((n,r)=>n+r.deaths,0),samples:rows.length*rows[0].samples};
  };
  const baselines:Reading[]=[];
  for(const profile of tankProfiles) {
    try{baselines.push(await run(profile));}catch{signal.throwIfAborted();}
  }
  // With an incomplete or fatal baseline no replacement can pass all
  // encounters. Keep the leading comparisons for diagnosis in that case.
  const canQualify=baselines.length===tankProfiles.length&&baselines.every(r=>!r.deaths);
  await compareTankOptions(sorted,signal,async option=>{
    const trials:TankTrial[]=[];
    for(const before of baselines){
      try{
        const after=await run(before.profile,option);
        trials.push({engine,before,after});
      }catch{signal.throwIfAborted();}
    }
    return trials;
  },canQualify);
  progress({phase:"simulating",completed:executions,total:executions});
  return executions;
}
