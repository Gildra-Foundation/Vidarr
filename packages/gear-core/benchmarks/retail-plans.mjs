/** Deterministic paired comparison across two checkouts. Actual planner and
 * market candidate types, synthetic inputs and offline measurements only. */
import assert from "node:assert/strict";
import {resolve} from "node:path";
import {pathToFileURL} from "node:url";
const [archive, oldKernel, trials="100"]=process.argv.slice(2);
const currentKernel=process.env.GILDRA_GEAR_WASM;
assert.ok(currentKernel && oldKernel && archive);
const load=root=>import(pathToFileURL(resolve(root,"apps/web/lib/wow/auctionGearPlanner.ts")));
const old=await load(archive), live=await load(".");
const engine="SimulationCraft offline regression";
const slots=["HEAD","CHEST","WRIST","WAIST","LEGS","BACK","FEET","HANDS"];
const stats=["crit_rating","haste_rating","mastery_rating","versatility_rating"];
function market(seed) {
  let r=seed;
  function rand(n){r=(Math.imul(r,1664525)+1013904223)>>>0;return r%n;}
  const [specId,spec,primary]=[[72,"fury","strength"],[63,"fire","intellect"],[260,"outlaw","agility"]][seed%3];
  const selectedSlots=slots.slice(0,3+rand(6));
  const equipped=new Map(),options=[],loadout=[];
  const measurement=(dps,iterations)=>({dps,iterations,engine,confidence:95,dpsError:0.25});
  const slopes=Object.fromEntries([primary,...stats].map(k=>[k,[rand(5)/3,rand(6)/3]]));
  const pairs=Object.fromEntries(stats.flatMap((k,i)=>stats.slice(i+1).map(l=>[k+"+"+l,rand(120)-60])));
  const weights={spec,primary,step:150,slopes,...(seed%4?{pairResiduals:pairs}:{})};
  const baseline={...measurement(1000,100),...(seed%5?{auctionWeightsV1:weights}:{})};
  const values=()=>Object.fromEntries([primary,...stats].map(k=>[k,30+rand(250)]));
  for (const [i,slotType] of selectedSlots.entries()) {
    equipped.set(slotType,{stats:values()});
    const inventoryType=[1,5,9,6,7,16,8,10][i];
    loadout.push({slotType,itemId:500+i,inventoryType,itemSubclassId:4,limitCategoryId:20+i});
    const width=1+rand(4);
    for(let j=0;j<width;j++) {
      const id=1+options.length;
      options.push({id:"o"+id,auctionId:id,costCopper:1+rand(80),quantity:1,variantKey:"base",
        candidate:{itemId:id,slotType,inventoryType,itemClassId:4,itemSubclassId:4,eligible:true,compatibility:{specId},
          constraints:rand(4)===0?{limitCategoryId:20+rand(selectedSlots.length)}:{},
          variants:[{key:"base",itemLevel:100+rand(5),bonusIds:[],resolution:{engine,nativeNoItemEffects:!!rand(5),
            enhancements:{status:"verified",socketCount:0},stats:values()}}]}});
    }
  }
  const calls=[];
  const simulate=iterations=>async selection=>{
    const ids=selection.map(o=>o.auctionId);
    calls.push([iterations,ids]);
    return measurement(1000+ids.reduce((sum,id)=>sum+((id*seed)%51)-13,0),iterations);
  };
  return {calls,input:{options,loadout,specId,selectedSlots,baseline,objective:seed%2?"dps":"value",
    weightContext:{spec,equipped},budgetCopper:30+rand(300),market:{sourceUpdatedAt:new Date().toISOString()},
    searchId:"trace"+seed,signal:new AbortController().signal,maxNewSimulations:7,maxAssignments:40,
    simulate:simulate(100),...(seed%3?{quickProbe:simulate(32),reuseAppliedStats:true}:{})}};
}
async function run(planner,kernel,seed){
  process.env.GILDRA_GEAR_WASM=kernel;
  const {input,calls}=market(seed);
  const a=await planner.assembleAuctionGear(input);
  const b=await planner.assembleAuctionGear({...input,checkpoint:structuredClone(a.checkpoint)});
  const pick=({checkpoint:c,result:r})=>[c.seedSelections,c.jointPairScores,c.nextSeed,c.nextPair,c.cursor,c.exhausted,
    c.quickScreenedOut,c.best,c.bestDpsConfirmed,c.bestValueConfirmed,r.bestValueConfirmed,r.bestDpsConfirmed];
  return {calls,first:pick(a),resumed:pick(b)};
}
let calls=0;
for(let seed=1;seed<=Number(trials);seed++){
  const ref=await run(old,oldKernel,seed), candidate=await run(live,currentKernel,seed);
  try {assert.deepEqual(candidate,ref)} catch(e) {console.error("market",seed);throw e}
  calls+=ref.calls.length;
}
console.log(JSON.stringify({markets:Number(trials),calls,continuations:Number(trials),matched:true}));
