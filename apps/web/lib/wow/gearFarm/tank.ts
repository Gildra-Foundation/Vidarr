import {roleBuild,roleBuildHeader,roleEngine} from "./roleEngine";
import {rankRoleTargets} from "./role";
import {prepareGearLoadout} from "../gearSimulation";
import type {GearLoadoutItem} from "../gearCompatibility";
import type {FarmSimulationOption} from "./confirmation";
import type {FarmProgress} from "./types";
import type {BattleNetSimulationSnapshot} from "../battleNetCharacterDetails";

type Profile="melee"|"magic";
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

// Simulate only the visible, independent single-slot comparisons. Never infer
// a combined survival score by summing changes, DTPS, absorption or healing.
export async function measureTanks(options:FarmSimulationOption[],armory:BattleNetSimulationSnapshot,
  loadout:GearLoadoutItem[],spec:string,full:boolean,signal:AbortSignal,progress:(p:FarmProgress)=>void) {
  const sorted=options.filter(o=>o.target.roleGain).sort((a,b)=>rankRoleTargets(a.target,b.target));
  const top=sorted.filter((o,i)=>sorted.findIndex(x=>x.target.slotType===o.target.slotType)===i);
  if(!top.length)return 0;
  let executions=0,engine="";
  const total=(top.length+1)*2;
  const run=async(profile:Profile,option?:FarmSimulationOption)=>{
    signal.throwIfAborted();
    const prepared=prepareGearLoadout({selections:option?[option]:[],equipment:armory.equipment,loadout,specId:armory.activeSpecializationId});
    if(prepared.removedSlots.length)throw new Error("extra_slot_removed");
    const expected=option?.candidate.variants.find(v=>v.key===option.variantKey)?.resolution?.engine;
    if(option&&expected!==engine)throw new Error("simulation_version_changed");
    progress({phase:"simulating",completed:executions++,total});
    const url=(process.env.ROTATION_WORKER_URL??"http://127.0.0.1:58082").replace(/\/$/,"");
    const res=await fetch(url+"/v1/wow/rotation/simulations",{method:"POST",cache:"no-store",
      headers:{"Content-Type":"application/json","X-Gildra-Tank-Profile":profile,[roleBuildHeader]:roleBuild},
      signal:AbortSignal.any([signal,AbortSignal.timeout(50000)]),
      body:JSON.stringify({spec,scenario:"single-target",fightLengthSeconds:120,targets:1,
        precision:full?"auction-finalist":"auction-candidate",actionListMode:"native",
        talentLoadout:armory.activeTalentLoadout,armory:{profile:armory.profile,specializations:armory.specializations,equipment:prepared.equipment},
        ...(option?{gearChanges:prepared.changes}:{})})});
    if(!res.ok||res.headers.get(roleBuildHeader)!==roleBuild||res.headers.get("x-gildra-engine")!=="simulationcraft")throw new Error("simulation_unavailable");
    const row=await res.json();
    const reading=tankReading(row,profile,full?750:100,engine);
    engine=row.engine;
    return reading;
  };
  for(const profile of ["melee","magic"] as const) {
    let before:Reading;
    try{before=await run(profile);}catch{signal.throwIfAborted();continue;}
    for(const option of top) {
      try {
        const after=await run(profile,option);
        (option.target.tank??=[]).push({engine,before,after});
      } catch {signal.throwIfAborted();}
    }
  }
  progress({phase:"simulating",completed:executions,total:executions});
  return executions;
}
