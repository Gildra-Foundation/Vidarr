// Run from apps/web with node --experimental-strip-types --import ./tests/atlas/resolve.mjs scripts/benchmark-gear-selection.mjs
// Local fixtures and a deterministic simulation double. Measures planner CPU, not SimulationCraft.
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";
import {measureFarmSets,selectFarmPlans} from "../lib/wow/gearFarm/loadouts.ts";
import {pickerRecord} from "../lib/forever/database/picker.ts";

async function benchmark(name,iterations,run) {
  const reference=JSON.stringify(await run());
  const samples=[];
  for(let i=0;i<13;i++){
    const start=performance.now();
    let result;
    for(let n=0;n<iterations;n++)result=await run();
    samples.push((performance.now()-start)/iterations);
    assert.equal(JSON.stringify(result),reference);
  }
  console.log(name, samples.sort((a,b)=>a-b)[6].toFixed(4),"ms",createHash("sha256").update(reference).digest("hex").slice(0,16));
}
const measurement=dps=>({dps,dpsError:10,confidence:95,iterations:750,engine:"synthetic"});
const settings={objective:"efficient",mode:"full"};
const finalists=Array.from({length:256},(_,i)=>{
  const deltaDps=(i*173)%241;
  return {plan:{route:i%11===0?["inventory"]:Array.from({length:1+i%3},(_,j)=>"stop"+j),
    deltaDps,costCopper:(i%5)*10000,deltaPercent:deltaDps/100,marginPercent:0.1},measurement:measurement(10000+deltaDps)};
});
await benchmark("retail-ranking-256",100,()=>selectFarmPlans(finalists,settings));
const slots=["TRINKET_1","TRINKET_2"];
const input={
  baseline:measurement(10000),settings,signal:new AbortController().signal,progress(){},specId:72,
  simulate:async prepared=>measurement(10100+prepared.changes[0].itemId%20),
  equipment:{equipped_items:slots.map((type,i)=>({slot:{type},item:{id:99-i}}))},
  loadout:slots.map((slotType,i)=>({slotType,itemId:99-i,inventoryType:12,itemSubclassId:0})),
  options:Array.from({length:34},(_,i)=>{
    const slotType=slots[i%2];
    return {activityId:"dungeon",variantKey:"base",measurement:measurement(9900),target:{verification:"not_upgrade",deltaDps:-100},
      candidate:{eligible:true,slotType,itemId:900000+i,inventoryType:12,itemSubclassId:0,constraints:{},compatibility:{specId:72},
        variants:[{key:"base",itemLevel:139,bonusIds:[100],contextId:17,modifiers:[],resolution:{engine:"synthetic",requiredLevel:78,stats:{}}}]}};
  }),
};
await benchmark("retail-64-pairs",12,async()=>{
  const results=await measureFarmSets(input);
  assert.equal(results.simulations,64);
  return results.plans.map(row=>row.options.map(o=>o.candidate.itemId));
});
const media=JSON.parse(readFileSync("data/wow/forever/picker-media.json"));
const items=media.raidIds.slice(0,32);
await benchmark("forever-32-items",100,()=>Promise.all(items.map(pickerRecord)));
const batches=Array.from({length:4},(_,i)=>media.raidIds.slice(i*32,i*32+32));
await benchmark("forever-4-polls",1,async()=>{
  const results=[];
  for(const batch of batches)results.push(await Promise.all(batch.map(pickerRecord)));
  return results;
});
