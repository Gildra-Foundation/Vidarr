// SYNTHETIC ONLY: algorithm/transport contracts, never live catalog or DPS evidence.
import assert from 'node:assert/strict';
import { optimizeAuctionGearEnhancements } from '../lib/wow/auctionGearEnhancementOptimizer.ts';
const gem = {key:'gem',kind:'gem',consumableItemId:100,simulationId:100};
const enchant = {key:'enchant',kind:'enchant',consumableItemId:200,simulationId:900};
const slot = {slotType:'HEAD',variantKey:'exact-bonus-1',metadataKey:'rules-1',owned:false,sockets:[{key:'a',type:'prismatic'},{key:'b',type:'prismatic'}]};
const now = Date.now();
const calls=[];
const base = {slots:[slot],catalog:{version:'synthetic-v1',complete:false,resolve:()=>({verified:true,enchantApplicable:true,enchantChoices:[enchant],gemChoices:{a:[gem],b:[gem]}})},
 character:{},prices:{sourceUpdatedAt:new Date(now).toISOString(),prices:{100:{ladder:[[10,1],[20,2]]},200:{ladder:[[40,1]]}}},itemsCopper:50,budgetCopper:120,
 simulationIdentity:'profile/engine/scenario',signal:new AbortController().signal,limits:{simulations:12},now,
 simulate:async c=>{calls.push(c);return {dps:1234,dpsError:1,confidence:95,iterations:100,engine:'SimulationCraft synthetic'};}};
let result=await optimizeAuctionGearEnhancements(base);
assert.equal(result.complete,true);assert.equal(calls.length,1);assert.equal(result.catalogComplete,false);
assert.deepEqual(calls[0].slots,[{slotType:'HEAD',variantKey:'exact-bonus-1',enchantId:900,gemIds:[100,100]}]);
assert.equal(calls[0].totalCopper,120);assert.equal(calls[0].fullyEnhanced,true);
assert.deepEqual(calls[0].consumables.map(({itemId,quantity,quotedCopper})=>({itemId,quantity,quotedCopper})),[{itemId:100,quantity:2,quotedCopper:30},{itemId:200,quantity:1,quotedCopper:40}]);
assert(result.configurations.some(c=>!c.fullyEnhanced));
for (const override of [{budgetCopper:119},{prices:{...base.prices,prices:{100:{ladder:[[10,1]]},200:{ladder:[[40,1]]}}}},{prices:{...base.prices,sourceUpdatedAt:null}},{prices:{...base.prices,sourceUpdatedAt:new Date(now-3*3600000).toISOString()}}]) {
 calls.length=0; const r=await optimizeAuctionGearEnhancements({...base,...override});assert.equal(calls.length,0);assert.equal(r.finalists.length,0);
}
const limitedGem={...gem,category:{id:'unique-gem',limit:1}};
calls.length=0;
await optimizeAuctionGearEnhancements({...base,catalog:{...base.catalog,resolve:()=>({verified:true,enchantApplicable:true,enchantChoices:[enchant],gemChoices:{a:[limitedGem],b:[limitedGem]}})}});
assert.equal(calls.length,0);
const professionGem={...gem,profession:{id:755,rank:50}};
const professional={...base,catalog:{...base.catalog,resolve:()=>({verified:true,enchantApplicable:true,enchantChoices:[enchant],gemChoices:{a:[professionGem],b:[professionGem]}})}};
assert.equal((await optimizeAuctionGearEnhancements(professional)).finalists.length,0);
assert.equal((await optimizeAuctionGearEnhancements({...professional,character:{professions:{755:50}}})).finalists.length,1);
const owned={...slot,owned:true,installed:{enchant,gems:[gem,gem]}};
result=await optimizeAuctionGearEnhancements({...base,slots:[owned],prices:{...base.prices,prices:{}},budgetCopper:50});
assert.equal(result.finalists[0].configuration.totalCopper,50);assert.deepEqual(result.finalists[0].configuration.consumables,[]);
assert.equal(result.visited,1);
const retainedOther={...owned,slotType:'CHEST',installed:{enchant,gems:[limitedGem,gem]}};
assert.equal((await optimizeAuctionGearEnhancements({...base,slots:[retainedOther,{...owned,installed:{enchant,gems:[limitedGem,gem]}}]})).finalists.length,0);
calls.length=0;
result=await optimizeAuctionGearEnhancements({...base,limits:{configurations:2}});
assert.equal(result.complete,false);assert.equal(result.visited,2);
while(!result.complete) result=await optimizeAuctionGearEnhancements({...base,limits:{configurations:2},checkpoint:result.checkpoint});
assert.equal(calls.length,1);assert.equal(result.finalists.length,1);
const resumed=await optimizeAuctionGearEnhancements({...base,checkpoint:result.checkpoint});assert.equal(resumed.simulations,0);assert.equal(calls.length,1);
await assert.rejects(()=>optimizeAuctionGearEnhancements({...base,simulationIdentity:'different-scenario',checkpoint:result.checkpoint}),/checkpoint_changed/);
const yielded=await optimizeAuctionGearEnhancements({...base,shouldYield:()=>true});assert.equal(yielded.visited,0);assert.equal(yielded.complete,false);
const unknown=await optimizeAuctionGearEnhancements({...base,catalog:{...base.catalog,resolve:()=>({verified:false,reason:'unknown_rules'})}});assert(unknown.reasons.includes('unknown_rules'));assert.equal(unknown.finalists.length,0);
console.log('Synthetic enhancement contracts passed: whole-set quantities/budget, unknown/stale prices, categories, professions, retained equipment, exact simulation, bounded resume/cache.');
