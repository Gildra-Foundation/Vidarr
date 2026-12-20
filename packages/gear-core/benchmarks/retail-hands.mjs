/** Synthetic price-only control. Many armor prefixes reuse a pair of weapon
 * pools. Include a shared stack and equal costs. No accounts or combat. */
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {pathToFileURL} from "node:url";
import {resolve} from "node:path";
const [root,expected,repeats="5"]=process.argv.slice(2);
const {createAuctionGearEnhancedLoadoutIterator:create}=await import(pathToFileURL(resolve(root,"apps/web/lib/wow/auctionGearEnhancedLoadouts.ts")));
const inventory={HEAD:1,NECK:2,SHOULDER:3,BACK:16,CHEST:5,WRIST:9,HANDS:10,WAIST:6,LEGS:7,FEET:8,FINGER_1:11,FINGER_2:11,TRINKET_1:12,TRINKET_2:12,MAIN_HAND:13,OFF_HAND:13};
function option(id,slot,cost=10,extra={}){
 const candidate={entityId:`entity-${id}`,itemId:id,name:`Synthetic ${id}`,slotType:slot,itemLevel:100,inventoryType:inventory[slot],itemClassId:slot.endsWith('HAND')?2:4,itemSubclassId:slot.endsWith('HAND')?7:4,eligible:true,rejectionReasons:[],constraints:{uniqueEquipped:false,crafted:false,allowableClassMask:'0',requiredLevel:1},compatibility:{specId:72,method:'specialization',itemClassId:4,itemSubclassId:4},variants:[{key:'exact',itemLevel:100,contextId:0,bonusIds:[]}]};
 return{id:`${id}:${slot}`,auctionId:id,quantity:1,costCopper:cost,variantKey:'exact',candidate,...extra};
}
const cappedFixtureEngine = 'SimulationCraft fixture · 18428cd';
function cappedLot(id,slot,cost,tuning,quantity=1) {
  const o=option(id,slot,cost,{quantity});o.candidate.itemId=41116;
  const v=o.candidate.variants[0];v.key=o.variantKey='native-'+tuning;
  Object.assign(v,{bonusIds:[13663,13900],modifiers:[{type:9,value:90},{type:28,value:tuning}],
   resolution:{engine:cappedFixtureEngine,metadataVersion:3,nativeNoItemEffects:true,nativeContentTuningV1:[tuning,90],
    nativeArmorCurveV1:[90,tuning,100],enhancements:{status:'verified',socketCount:0,socketColors:[0,0,0],socketBonusId:0}}});
  return o;
 }

const slots=["HEAD","CHEST","MAIN_HAND","OFF_HAND"];
const options=slots.flatMap((slot,axis)=>Array.from({length:axis<2?5:10},(_,i)=>
  axis<2 ? option(100+axis*20+i,slot,2+i) : cappedLot(i+1,slot,[7,7,9,14,16][i%5],101+i,i%3===0?2:1)));
const input={specId:72,selectedSlots:slots,loadout:[],equipment:{equipped_items:[]},options,
  engine:cappedFixtureEngine,nativeLotGroups:5,budgetCopper:100};
const signal=new AbortController().signal;
async function run(audit){
  const digest=createHash("sha256");
  const began=performance.now();
  const it=create(input);
  let state=it.initialState(),count=0;
  while(!state.exhausted){
    const batch=await it.nextBatch(state,{maxResults:128,maxAssignments:128,signal});
    if (audit)for (const row of batch.loadouts)digest.update(JSON.stringify([row.options.map(o=>o.id),row.spentCopper]));
    state=batch.state;
    count+=batch.loadouts.length;
  }
  return {visited:state.visited,count,ms:performance.now()-began,digest:digest.digest("hex")};
}
const reference=await run(true);
if(expected)assert.equal(reference.digest,expected);
const times=[];
for(let i=-1;i<Number(repeats);i++){
  const trial=await run(false);
  assert.equal(trial.count,reference.count);
  if(i>=0)times.push(trial.ms);
}
console.log(JSON.stringify({...reference,ms:times.sort((a,b)=>a-b)[Math.floor(times.length/2)],trials:times.length}));
