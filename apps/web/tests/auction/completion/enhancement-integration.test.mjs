import assert from 'node:assert/strict';
import test from 'node:test';
import { optimizeAuctionGearEnhancements } from '../../../lib/wow/auctionGearEnhancementOptimizer.ts';
import { prepareGearLoadout } from '../../../lib/wow/gearSimulation.ts';
import { auctionGearMechanicalKey, createAuctionGearMechanicalCache } from '../../../lib/wow/auctionGearMechanicalCache.ts';

// Synthetic rules and quotes, never live catalogue claims. The optimizer,
// equipment preparation and native mechanical cache are production modules.
const gem = { key:'synthetic-gem',kind:'gem',consumableItemId:950001,simulationId:950001 };
const enchant = { key:'synthetic-enchant',kind:'enchant',consumableItemId:950002,simulationId:8501 };
const measurement = dps => ({dps,dpsError:1,confidence:95,iterations:750,engine:'SimulationCraft synthetic-enhancements'});
const timestamp = new Date().toISOString();
const newSlot = (slotType='WRIST', extra={}) => ({slotType,variantKey:`synthetic-${slotType}`,metadataKey:`native-v2-${slotType}`,owned:false,
  sockets:[{key:'socket-0',type:'prismatic'}],...extra});
function fixture(overrides={}) {
  const calls=[];
  const input={slots:[newSlot('WRIST'),newSlot('HEAD')],
    catalog:{version:'synthetic-rules-v1',complete:true,resolve:slot=>({verified:true,enchantApplicable:true,enchantChoices:[enchant],
      gemChoices:Object.fromEntries(slot.sockets.map(socket=>[socket.key,[gem]]))})},character:{},
    prices:{sourceUpdatedAt:timestamp,prices:{[gem.consumableItemId]:{ladder:[[30,1],[40,3]]},[enchant.consumableItemId]:{ladder:[[20,5]]}}},
    itemsCopper:100,budgetCopper:210,simulationIdentity:'synthetic-profile:single-target:120:1',signal:new AbortController().signal,
    limits:{configurations:128,simulations:12,finalists:3},simulate:async config=>{calls.push(structuredClone(config));return measurement(1200);},...overrides};
  return {input,calls};
}
function candidate(slot) {
  return {entityId:`synthetic-${slot.slotType}`,itemId:slot.slotType==='HEAD'?960001:960002,name:'Synthetic replacement',slotType:slot.slotType,
    itemLevel:150,inventoryType:slot.slotType==='HEAD'?1:9,itemClassId:4,itemSubclassId:4,
    constraints:{uniqueEquipped:false,crafted:false,allowableClassMask:'1',requiredLevel:1},
    compatibility:{specId:72,method:'specialization',itemClassId:4,itemSubclassId:4},eligible:true,rejectionReasons:[],
    provenance:{buildId:1},season:{id:'synthetic',patch:'synthetic',status:'current',evidence:'synthetic'},source:{type:'auction',evidence:'synthetic'},
    variants:[{key:slot.variantKey,itemLevel:150,bonusIds:[101],contextId:13}]};
}
function prepare(configuration) {
  const equipment={equipped_items:[{item:{id:970001},slot:{type:'HEAD'}},{item:{id:970002},slot:{type:'WRIST'}}]};
  const loadout=[{slotType:'HEAD',itemId:970001,inventoryType:1,itemSubclassId:4},{slotType:'WRIST',itemId:970002,inventoryType:9,itemSubclassId:4}];
  return prepareGearLoadout({specId:72,equipment,loadout,selections:configuration.slots.map(slot=>({candidate:candidate(slot),variantKey:slot.variantKey,
    customization:{enchantId:slot.enchantId,gemIds:slot.gemIds}}))});
}

test('complete set pays repeated consumables at actual quantity tiers and respects the inclusive total budget',async()=>{
  const {input,calls}=fixture();
  const result=await optimizeAuctionGearEnhancements(input);
  assert.equal(result.complete,true); assert.equal(calls.length,1);
  const full=result.finalists[0].configuration;
  assert.equal(full.totalCopper,210); assert.equal(full.itemsCopper,100);
  assert.deepEqual(full.consumables,[{itemId:950001,quantity:2,quotedCopper:70,levels:[{unitCopper:30,quantity:1},{unitCopper:40,quantity:1}],missingQuantity:0},{itemId:950002,quantity:2,quotedCopper:40,levels:[{unitCopper:20,quantity:2}],missingQuantity:0}]);
  const lower=fixture({budgetCopper:209});
  const rejected=await optimizeAuctionGearEnhancements(lower.input);
  assert.equal(lower.calls.length,0); assert.equal(rejected.finalists.length,0);
  assert(rejected.configurations.some(config=>config.fullyEnhanced&&config.status==='over_budget'&&config.totalCopper===210));
});

test('unknown prices and insufficient identical-gem stock never become a free or simulated full upgrade',async()=>{
  for(const prices of [{[gem.consumableItemId]:{ladder:[[30,5]]}},
    {[gem.consumableItemId]:{ladder:[[30,1]]},[enchant.consumableItemId]:{ladder:[[20,5]]}}]) {
    const {input,calls}=fixture({prices:{sourceUpdatedAt:timestamp,prices}});
    const result=await optimizeAuctionGearEnhancements(input);
    assert.equal(calls.length,0); assert.equal(result.finalists.length,0);
    const full=result.configurations.find(config=>config.fullyEnhanced);
    assert.equal(full.status,'price_unknown'); assert.equal(full.totalCopper,null);
    assert(full.consumables.some(row=>row.quotedCopper===null));
  }
});

test('shared gem category is checked against retained equipment and owned gems are not credited as inventory',async()=>{
  const uniqueGem={...gem,category:{id:'synthetic-shared-category',limit:1}};
  const ordinary={...gem,key:'synthetic-ordinary',consumableItemId:950003,simulationId:950003};
  const owned=newSlot('FINGER_1',{owned:true,installed:{enchant,gems:[uniqueGem]}});
  const {input,calls}=fixture({slots:[owned,newSlot()],budgetCopper:1000,
    prices:{sourceUpdatedAt:timestamp,prices:{950001:{ladder:[[30,5]]},950002:{ladder:[[20,5]]},950003:{ladder:[[40,5]]}}},
    catalog:{version:'synthetic-category-v1',complete:true,resolve:slot=>({verified:true,enchantApplicable:true,enchantChoices:[enchant],gemChoices:{'socket-0':[uniqueGem,ordinary]}})}});
  const result=await optimizeAuctionGearEnhancements(input);
  assert.equal(calls.length,1);
  const best=result.finalists[0].configuration;
  assert.deepEqual(best.slots.find(slot=>slot.slotType==='FINGER_1').gemIds,[950001]);
  assert.deepEqual(best.slots.find(slot=>slot.slotType==='WRIST').gemIds,[950003]);
  assert.deepEqual(best.consumables,[{itemId:950002,quantity:1,quotedCopper:20,levels:[{unitCopper:20,quantity:1}],missingQuantity:0},{itemId:950003,quantity:1,quotedCopper:40,levels:[{unitCopper:40,quantity:1}],missingQuantity:0}]);
  assert.equal(best.totalCopper,160,'Retained improvements cost nothing but cannot pay for another slot');
});

test('unknown character professions do not authorize profession-restricted improvements',async()=>{
  const restricted={...gem,profession:{id:755,rank:100}};
  const make=character=>fixture({slots:[newSlot()],character,
    catalog:{version:'synthetic-profession-v1',complete:true,resolve:()=>({verified:true,enchantApplicable:true,enchantChoices:[enchant],gemChoices:{'socket-0':[restricted]}})}});
  const unknown=make({}); const denied=await optimizeAuctionGearEnhancements(unknown.input);
  assert.equal(unknown.calls.length,0); assert.equal(denied.finalists.length,0);
  const known=make({professions:{755:100}}); const allowed=await optimizeAuctionGearEnhancements(known.input);
  assert.equal(known.calls.length,1); assert.equal(allowed.finalists.length,1);
});

test('real loadout preparation sends precisely the priced gem item IDs and enchant IDs to native input',async()=>{
  const {input}=fixture(); const requests=[];
  input.simulate=async configuration=>{
    const prepared=prepare(configuration); requests.push({configuration:structuredClone(configuration),changes:prepared.changes});
    return measurement(1100+prepared.changes.reduce((sum,change)=>sum+change.gemIds.length*10+Number(Boolean(change.enchantId)),0));
  };
  const result=await optimizeAuctionGearEnhancements(input);
  assert.equal(requests.length,1);
  for(const change of requests[0].changes) {
    assert.equal(change.enchantId,enchant.simulationId);
    assert.deepEqual(change.gemIds,[gem.simulationId]);
    assert.deepEqual(change.bonusIds,[101]); assert.equal(change.contextId,13);
  }
  assert.equal(requests[0].configuration.totalCopper,result.finalists[0].configuration.totalCopper);
  assert.equal(result.finalists[0].simulation.dps,1122);
});

test('actual mechanical cache separates paid customization and encounter identity',async()=>{
  const {input}=fixture(); const result=await optimizeAuctionGearEnhancements(input);
  const changes=prepare(result.finalists[0].configuration).changes;
  const request={spec:'fury-warrior',scenario:'single-target',fightLengthSeconds:120,targets:1,gearChanges:changes};
  const key=auctionGearMechanicalKey('synthetic-profile',request), cache=createAuctionGearMechanicalCache();
  cache.set(key,measurement(1234));
  const changed=structuredClone(request);changed.gearChanges[0].gemIds=[950003];
  const changedEnchant=structuredClone(request);changedEnchant.gearChanges[0].enchantId=8502;
  for(const other of [changed,changedEnchant,{...request,scenario:'aoe',targets:5}]) {
    const otherKey=auctionGearMechanicalKey('synthetic-profile',other);
    assert.notEqual(otherKey,key);assert.equal(cache.get(otherKey,'SimulationCraft synthetic-enhancements'),undefined);
  }
  assert.equal(cache.get(key,'SimulationCraft synthetic-enhancements').dps,1234);
});

test('serialized continuation retains priced finalists and never repeats already simulated configurations',async()=>{
  const second={...gem,key:'synthetic-second-gem',consumableItemId:950003,simulationId:950003};
  const {input,calls}=fixture({slots:[newSlot()],budgetCopper:1000,limits:{configurations:128,simulations:1,finalists:3},
    prices:{sourceUpdatedAt:timestamp,prices:{950001:{ladder:[[30,5]]},950002:{ladder:[[20,5]]},950003:{ladder:[[40,5]]}}},
    catalog:{version:'synthetic-resume-v1',complete:true,resolve:()=>({verified:true,enchantApplicable:true,enchantChoices:[enchant],gemChoices:{'socket-0':[gem,second]}})}});
  let result=await optimizeAuctionGearEnhancements(input);
  assert.equal(result.complete,false); assert.equal(calls.length,1);
  for(let step=0;step<5&&!result.complete;step++) result=await optimizeAuctionGearEnhancements({...input,checkpoint:JSON.parse(JSON.stringify(result.checkpoint))});
  assert.equal(result.complete,true);assert.equal(calls.length,2);
  assert.equal(new Set(calls.map(config=>config.key)).size,2);assert.equal(result.finalists.length,2);
  await optimizeAuctionGearEnhancements({...input,checkpoint:JSON.parse(JSON.stringify(result.checkpoint))});
  assert.equal(calls.length,2);
});

test('quote or rules changes invalidate continuation and stale markets cannot certify a full upgrade',async()=>{
  const {input,calls}=fixture(); const result=await optimizeAuctionGearEnhancements(input);
  for(const changed of [{...input,prices:{...input.prices,prices:{...input.prices.prices,950001:{ladder:[[100,5]]}}}},
    {...input,catalog:{...input.catalog,version:'synthetic-rules-v2'}}, {...input,simulationIdentity:'synthetic-profile:aoe:120:5'}]) {
    await assert.rejects(optimizeAuctionGearEnhancements({...changed,checkpoint:result.checkpoint}),/enhancement_checkpoint_changed/);
  }
  assert.equal(calls.length,1);
  const stale=fixture({prices:{...input.prices,sourceUpdatedAt:'2000-01-01T00:00:00Z'}});
  const old=await optimizeAuctionGearEnhancements(stale.input);
  assert.equal(stale.calls.length,0);assert.equal(old.finalists.length,0);
  assert(old.configurations.some(config=>config.fullyEnhanced&&config.status==='market_unverified'));
});
