import {createHash} from "node:crypto";
import {fetchTankSample,TankWorkerBusy} from "./tankQueue";
import {roleBuild,roleBuildHeader,roleEngine} from "./roleEngine";
import {rankRoleTargets,supportsRoleRoute} from "./role";
import {prepareGearLoadout} from "../gearSimulation";
import type {GearLoadoutItem} from "../gearCompatibility";
import type {FarmSimulationOption} from "./confirmation";
import type {FarmProgress} from "./types";
import type {BattleNetSimulationSnapshot} from "../battleNetCharacterDetails";

import {compareTankDamage,mixedSeeds,tankProfiles} from "./tankComparison";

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
  measure:(option:FarmSimulationOption,alternate:boolean)=>Promise<TankTrial[]>,canQualify:boolean,capacity:1|2) {
  const slots=new Map<string,FarmSimulationOption[]>();
  for(const option of options){
    const slot=option.target.slotType;
    const queue=slots.get(slot)??[];
    queue.push(option);
    slots.set(slot,queue);
  }
  // A slot's next candidate depends on its predecessor. Independent slots
  // can fill the gap after the fifth mixed seed without adding worker permits.
  for(let round=0;slots.size;round++){
    const pending=Array.from(slots);
    let next=0;
    let failed=false;
    const consume=async()=>{
      while(!failed && next<pending.length){
        signal.throwIfAborted();
        const [slot,queue]=pending[next++];
        const option=queue[round];
        try{
          const trials=await measure(option,round>0);
          signal.throwIfAborted();
          if(trials.length)option.target.tank=trials;
          if(!canQualify||round+1===queue.length||supportsRoleRoute(option.target))slots.delete(slot);
        }catch(error){
          failed=true;
          throw error;
        }
      }
    };
    const results=await Promise.allSettled(Array.from({length:Math.min(capacity,pending.length)},consume));
    const failure=results.find(r=>r.status==="rejected");
    if(failure)throw failure.reason;
  }
}

async function tankCapacity(url:string,signal:AbortSignal) {
  signal.throwIfAborted();
  try {
    const response=await fetch(url+"/healthz",{cache:"no-store",
      signal:AbortSignal.any([signal,AbortSignal.timeout(2000)])});
    await response.body?.cancel();
    return response.ok&&response.headers.get("x-gildra-simulation-concurrency")==="2"?2:1;
  }catch{signal.throwIfAborted();return 1;}
}

function combineMixed(rows:Reading[]):Reading {
  // All five independent streams have the same number of post-warmup fights.
  const mean=(key:"dtps"|"healing"|"absorption")=>rows.reduce((n,r)=>n+r[key],0)/rows.length;
  return {profile:"mixed",dtps:mean("dtps"),healing:mean("healing"),absorption:mean("absorption"),
    dtpsStandardError:Math.hypot(...rows.map(r=>r.dtpsStandardError))/rows.length,
    deaths:rows.reduce((n,r)=>n+r.deaths,0),samples:rows.length*rows[0].samples};
}

// Retain only validated numeric samples indexed by a private digest. No
// armory, names or talents are stored. Without an owner all reuse is local.
const recent=new Map<string,{until:number;reading:Reading}>();

export async function measureTanks(options:FarmSimulationOption[],armory:BattleNetSimulationSnapshot,
  loadout:GearLoadoutItem[],spec:string,signal:AbortSignal,progress:(p:FarmProgress)=>void,owner?:string) {
  // Role searches hide the DPS precision selector. A 99-fight probe missed
  // adverse magic damage in both reference tanks, so always confirm the swap.
  // A fresh control must confirm the engine before prior samples can be reused.
  for(const {target} of options)delete target.tank;
  const sorted=options.filter(o=>o.target.roleGain?.metric==="stamina").sort((a,b)=>rankRoleTargets(a.target,b.target));
  if(!sorted.length)return {executions:0,cacheHits:0};
  const url=(process.env.ROTATION_WORKER_URL??"http://127.0.0.1:58082").replace(/\/$/,"");
  const capacity=await tankCapacity(url,signal);
  // Multiple sources can resolve to the very same equipped variant. Keep
  // separate keys for every damage profile, seed and submitted loadout.
  const readings=new Map<string,Reading>();
  let executions=0,cacheHits=0,engine="";
  const total=(tankProfiles.length-1+mixedSeeds.length)*(sorted.length+1);
  const sample=async(profile:Profile,option?:FarmSimulationOption,seed?:string)=>{
    signal.throwIfAborted();
    const prepared=prepareGearLoadout({selections:option?[option]:[],equipment:armory.equipment,loadout,specId:armory.activeSpecializationId});
    if(prepared.removedSlots.length)throw new Error("extra_slot_removed");
    const expected=option?.candidate.variants.find(v=>v.key===option.variantKey)?.resolution?.engine;
    if(option&&expected!==engine)throw new Error("simulation_version_changed");
    const body=JSON.stringify({spec,scenario:"single-target",fightLengthSeconds:120,targets:1,
      precision:"auction-finalist",actionListMode:"native",
      talentLoadout:armory.activeTalentLoadout,armory:{profile:armory.profile,specializations:armory.specializations,equipment:prepared.equipment},
      ...(option?{gearChanges:prepared.changes}:{})});
    const key=createHash("sha256").update(JSON.stringify([owner,url,roleBuild,roleEngine,profile,seed])).update(body).digest("hex");
    const cached=readings.get(key);
    if(cached){cacheHits++;return {...cached};}
    const saved=owner && engine===roleEngine ? recent.get(key) : undefined;
    if(saved && saved.until>Date.now()) {
      cacheHits++;
      readings.set(key,saved.reading);
      return {...saved.reading};
    }
    progress({phase:"simulating",completed:executions++,total});
    const res=await fetchTankSample(url+"/v1/wow/rotation/simulations",capacity,signal,{
      headers:{"Content-Type":"application/json","X-Gildra-Tank-Profile":profile,[roleBuildHeader]:roleBuild,...(seed?{"X-Gildra-Tank-Seed":seed}:{})},
      body});
    if(!res.ok||res.headers.get(roleBuildHeader)!==roleBuild||res.headers.get("x-gildra-engine")!=="simulationcraft")throw new Error("simulation_unavailable");
    if(seed&&res.headers.get("X-Gildra-Tank-Seed")!==seed)throw new Error("unverified_tank_seed");
    const row=await res.json();
    const reading=tankReading(row,profile,750,engine);
    engine=row.engine;
    if(owner){
      recent.set(key,{until:Date.now()+300_000,reading:{...reading}});
      if(recent.size>4096)recent.delete(recent.keys().next().value!);
    }
    readings.set(key,reading);
    return reading;
  };
  // Reduce in seed order even when independent slots finish out of order.
  let busy:TankWorkerBusy|undefined;
  const run=async(profiles:readonly Profile[],option?:FarmSimulationOption)=>{
    const requests:{profile:Profile;seed?:string;reading?:Reading}[]=[];
    for(const profile of profiles){
      if(profile==="mixed")for(const seed of mixedSeeds)requests.push({profile,seed});
      else requests.push({profile});
    }
    let next=0,mixedFailed=false;
    const consume=async()=>{
      while(!busy&&next<requests.length){
        signal.throwIfAborted();
        const request=requests[next++];
        if(request.profile==="mixed"&&mixedFailed)continue;
        try{request.reading=await sample(request.profile,option,request.seed);}
        catch(error){
          signal.throwIfAborted();
          // Admission failure says nothing about this item. Drain siblings
          // and stop, instead of promoting a lower-ranked alternative.
          if(error instanceof TankWorkerBusy){busy=error;return;}
          if(request.profile==="mixed")mixedFailed=true;
        }
      }
    };
    await Promise.all(Array.from({length:capacity},consume));
    signal.throwIfAborted();
    if(busy)throw busy;
    const results=new Map<Profile,Reading>();
    const mixed:Reading[]=[];
    for(const {profile,reading} of requests){
      if(!reading)continue;
      if(profile==="mixed")mixed.push(reading);
      else results.set(profile,reading);
    }
    if(mixed.length===mixedSeeds.length)results.set("mixed",combineMixed(mixed));
    return results;
  };
  const baselines=await run(tankProfiles);
  // With an incomplete or fatal baseline no replacement can pass all
  // encounters. Keep the leading comparisons for diagnosis in that case.
  const canQualify=baselines.size===tankProfiles.length&&[...baselines.values()].every(r=>!r.deaths);
  await compareTankOptions(sorted,signal,async (option,alternate)=>{
    const trials:TankTrial[]=[];
    const append=async(profiles:Profile[])=>{
      const measured=await run(profiles,option);
      for(const profile of profiles){
        const before=baselines.get(profile),after=measured.get(profile);
        if(before&&after)trials.push({engine,before,after});
      }
    };
    // A confirmed death or higher damage already disqualifies this swap.
    // Keep the measured reason visible. Never qualify a partial comparison.
    await append((["melee","magic"] as Profile[]).filter(p=>baselines.has(p)));
    const ruledOut=trials.some(t=>{
      const {kind}=compareTankDamage(t);
      return kind==="higher"||kind==="deaths";
    });
    if(!ruledOut && baselines.has("mixed") && (!alternate || trials.length===2))
      await append(["mixed"]);
    return trials;
  },canQualify,capacity);
  progress({phase:"simulating",completed:executions,total:executions});
  return {executions,cacheHits};
}
