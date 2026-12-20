import assert from 'node:assert/strict';
import test from 'node:test';
import { optimizeAuctionGearEnhancements as optimize } from '../../../lib/wow/auctionGearEnhancementOptimizer.ts';

const measured = dps => ({dps, dpsError:1, iterations:750, confidence:95, engine:'SimulationCraft receipt test'});
const choice = (kind,id,extra={}) => ({kind,key:String(id),simulationId:id,consumableItemId:id,...extra});
const gems = [choice('gem',8001),choice('gem',8002,{uniqueEquipped:true}),choice('gem',8003,{profession:{id:5,rank:8}})];
const scrolls = [choice('enchant',9001)];
function fixture(price) {
  return {
    exhaustive:true,simulationConcurrency:2,simulationBatchSize:12,simulationOwnedBatch:true,
    limits:{configurations:128,simulations:24}, signal:new AbortController().signal,
    slots:[{slotType:'HEAD',variantKey:'a',metadataKey:'test',owned:false,
      sockets:[{key:'a',type:'14'},{key:'b',type:'14'}]}],
    catalog:{version:'test',complete:true,resolve:()=>({verified:true,enchantApplicable:true,
      enchantChoices:scrolls,gemChoices:{a:gems,b:gems}})},
    prices:{sourceUpdatedAt:new Date().toISOString(),prices:{
      8001:{ladder:[[price,1],[9,1]]},8002:{ladder:[[4,2]]},8003:{ladder:[[1,2]]},9001:{ladder:[[7,1]]}}},
    itemsCopper:20,budgetCopper:36,character:{professions:{5:7}},simulationIdentity:'fixture',
    baseline:measured(1000),objective:'dps',simulate:async c=>measured(1010+c.totalCopper),
  };
}

function oracle(price) {
  const valid = [];
  for (const enchant of [0,9001]) for (const a of [0,8001,8002,8003]) for (const b of [0,8001,8002,8003]) {
    if (a===8003 || b===8003 || (a===8002 && b===8002)) continue;
    const cost = id => id===8001 ? price : id===8002 ? 4 : 0;
    const total = 20+(enchant?7:0)+cost(a)+(a===8001 && b===8001 ? 9 : cost(b));
    if (total<=36) valid.push([enchant,a,b,total]);
  }
  return valid.sort();
}

test('lookahead checks each visited receipt once within a fixed price snapshot',async t=>{
  // Count actual kernel invocations without exposing a production metrics hook.
  let checks=0;
  const Native = WebAssembly.Instance;
  t.mock.method(WebAssembly,'Instance',function (...args) {
    const api = new Native(...args).exports;
    return {exports:{...api,gear_run(op,...rest){
      if(op===32 || op===85) checks++;
      return api.gear_run(op,...rest);
    }}};
  });
  for (const price of [2,6]) {
    const input=fixture(price);
    checks=0;
    const result=await optimize(input);
    const count=checks;
    assert.equal(result.complete,true);
    const actual=result.configurations.map(c=>[c.slots[0].enchantId,...c.slots[0].gemIds,c.totalCopper]);
    assert.deepEqual(actual.sort(),oracle(price));
    let checkpoint;
    const visited=[];
    for (let turn=0;turn<40;turn++) {
      const serial=await optimize({...input,checkpoint,simulationConcurrency:1,limits:{configurations:4,simulations:2}});
      visited.push(...serial.configurations);
      checkpoint=structuredClone(serial.checkpoint);
      if (serial.complete) break;
    }
    assert.deepEqual(visited,result.configurations);
    assert.deepEqual(checkpoint,result.checkpoint);
    assert.ok(count>0);
    assert.equal(count,result.visited);
  }
});
