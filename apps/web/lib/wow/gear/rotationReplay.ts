import { conflictsWithRetailBuild } from "./retailTalents";
import "server-only";
import {createHash} from "node:crypto";
import {farmArchive} from "../gearFarm/archive";
import {auctionGearProfileFingerprint} from "../auctionGearFingerprint";
import {parseAuctionGearEncounter, type AuctionGearEncounter} from "../auctionGearScenarios";
import {gearPolicyCompiler,nativeGearSimulationMeasurement, type SimcGearChange} from "../gearSimulation";
import type {BattleNetSimulationSnapshot} from "../battleNetCharacterDetails";
import {supportedPolicy} from "./combatPolicy";

type Receipt = {
  source:"auction"|"farm";
  characterSlug:string;
  spec:string;
  engine:string;
  fingerprint:string;
  encounter:AuctionGearEncounter;
  equipment:Record<string,unknown>;
  changes:SimcGearChange[];
};
const archive=(owner:string,id:string)=>farmArchive(JSON.stringify(["rotation-replay-v1",owner,id]));
// Persist only the prepared items and selection, never the character profile or credentials.
// A missing archive must not prevent the original search from completing.
export function saveReplay(owner:string,receipt:Receipt){
  if(!owner||!supportedPolicy("retail",receipt.spec))return;
  const id=createHash("sha256").update(JSON.stringify([owner,receipt])).digest("hex");
  if(archive(owner,id)?.save({...receipt,compiler:gearPolicyCompiler,until:Date.now()+3600000}))return id;
}

export function readReplays(owner:string,ids:unknown,tokenOwner?:string){
  if(!owner||!Array.isArray(ids)||ids.length!==2||ids[0]===ids[1]||
      !ids.every(key=>typeof key==="string"&&/^[a-f0-9]{64}$/.test(key)))throw new Error("invalid_pair");
  const pair=ids.map((key):Receipt=>{
    const row=archive(owner,key)?.read() ??
      (tokenOwner&&tokenOwner!==owner ? archive(tokenOwner,key)?.read() : undefined);
    if(!(row?.until>Date.now()) || (row.encounter?.combatPolicy && row.compiler!==gearPolicyCompiler))throw new Error("expired_pair");
    return {...row,encounter:parseAuctionGearEncounter(row.encounter)};
  });
  const [a,b]=pair;
  if(a.spec!==b.spec||a.characterSlug!==b.characterSlug||a.fingerprint!==b.fingerprint||
     a.source!==b.source||a.engine!==b.engine)throw new Error("incompatible_pair");
  return pair;
}

export async function replayRotations(pair:Receipt[],armory:BattleNetSimulationSnapshot,signal:AbortSignal){
  if(auctionGearProfileFingerprint(armory)!==pair[0].fingerprint)throw new Error("snapshot_changed");
  const url=(process.env.ROTATION_WORKER_URL??"http://127.0.0.1:58082").replace(/\/$/,"")+"/v1/wow/rotation/simulations";
  if (pair.some(entry => conflictsWithRetailBuild(entry.encounter.combatPolicy, armory.activeTalentLoadout))) throw new Error("snapshot_changed");
  const rows: {dps:number[]; errors:number[]; delta:number}[]=[];
  // The two prepared equipment vectors may differ, e.g. offhand removal or an owned enchant.
  // Never apply both sets as changes against just one vector.
  for(const rotation of pair){
    const dps:number[]=[],errors:number[]=[];
    for(const gear of pair){
      signal.throwIfAborted();
      const response=await fetch(url,{
        method:"POST",cache:"no-store",redirect:"error",signal:AbortSignal.any([signal,AbortSignal.timeout(50000)]),
        headers:{"Content-Type":"application/json",...(rotation.source==="auction"?{"X-Gildra-Auction-Search":"1"}:{})},
        body:JSON.stringify({spec:rotation.spec,...rotation.encounter,precision:"auction-finalist",
          actionListMode:rotation.encounter.combatPolicy?"gear-policy":"native",talentLoadout:armory.activeTalentLoadout,
          armory:{profile:armory.profile,specializations:armory.specializations,equipment:gear.equipment},
          ...(gear.changes.length?{gearChanges:gear.changes}:{})}),
      });
      if(!response.ok||response.headers.get("x-gildra-engine")!=="simulationcraft")throw new Error("simulation_unavailable");
      const result=nativeGearSimulationMeasurement(await response.json());
      if(result.iterations!==750||result.engine!==rotation.engine)throw new Error("simulation_version_changed");
      dps.push(result.dps);
      errors.push(result.dpsError);
    }
    // Individual errors are available, covariance across these worker requests is unknown.
    rows.push({dps,errors,delta:dps[1]-dps[0]});
  }
  return {iterations:750,rows};
}
