import assert from "node:assert/strict";
import {snapshotLoadout} from "../lib/wow/snapshotLoadout.ts";
import {validateGearLoadout} from "../lib/wow/gearCompatibility.ts";
const ring={item:{id:281029},slot:{type:"FINGER_1"},inventory_type:{type:"FINGER"},item_class:{id:4},item_subclass:{id:0},unique_equipped:"Unique-Equipped"};
const base=snapshotLoadout(ring);
assert.throws(()=>validateGearLoadout([base,{...base,slotType:"FINGER_2"}],66),/unique/);
for(const patch of [{item_class:{id:2}},{unique_equipped:"Unique-Equipped: Family (1)"},{inventory_type:{type:"TRINKET"}}])assert.throws(()=>snapshotLoadout({...ring,...patch}));
console.log("PASS missing catalog record, instance proof and grouped restrictions");
import {restoredPricesMatch,weekExpired} from "../lib/wow/gearFarm/recheck.ts";
import {auctionVariantKey} from "../lib/wow/auctionItemVariant.ts";
const lot={itemId:2,auctionId:8,contextId:1,modifiers:[],bonusIds:[33],quantity:1,buyoutCopper:300};
const plans=[{items:[{target:{itemId:2},quantity:1,auctionId:8,priceCopper:300,variantKey:auctionVariantKey(lot)}],consumables:[{itemId:5,priceCopper:12,quantity:2}]}];
const prices={5:{ladder:[[6,2]]}};
assert(restoredPricesMatch(plans,[lot],prices));
assert(!restoredPricesMatch(plans,[],prices));
assert(!restoredPricesMatch(plans,[{...lot,buyoutCopper:1}],prices));
assert(!restoredPricesMatch(plans,[lot],{5:{ladder:[[6,1]]}}));
assert(weekExpired({week:{resetAt:new Date(100).toISOString()}},100));
assert(!weekExpired({week:{resetAt:new Date(100).toISOString()}},99));
console.log("PASS restored auction and consumable rechecks and weekly cutoff");
import {upgradeSteps,resourceCost} from "../lib/wow/gearFarm/resources.ts";
const ranks=[1,2,3].map(n=>({level:n,group:617,bonusId:n,seasonId:37,itemLevel:300+n,currency:{id:3445,amount:20}}));
const data={tracks:{617:ranks},bonuses:Object.fromEntries(ranks.map(r=>[r.bonusId,{upgrade:r,itemLevel:{amount:r.itemLevel,squishEra:2}}]))};
assert.equal(upgradeSteps(data,1,{hero:19}).length,0);
assert.deepEqual(upgradeSteps(data,1,{hero:40}).map(r=>r.upgrade.cost),[20,40]);
assert.throws(()=>resourceCost([{upgrade:{crest:"hero",cost:20}},{upgrade:{crest:"hero",cost:20}}],{hero:20}));
assert.throws(()=>resourceCost([{catalyst:{}},{catalyst:{}}],{charges:1}));
console.log("PASS seasonal rank proof and shared crest/charge limits");
import {catalystOutputs} from "../lib/wow/gearFarm/resources.ts";
const item={itemSetId:23,inventoryType:20,allowableClasses:[5],sources:[{instanceId:-100,encounterId:-100}]};
const live={items:new Map([[20,{...item,id:20}]])};
assert.equal(catalystOutputs(live,5).get("CHEST"),20);
assert.equal(catalystOutputs(live,1).size,0);
live.items.set(21,{...item,id:21});
assert.equal(catalystOutputs(live,5).size,0);
import {modelChange,ratingPercent} from "../lib/wow/gearFarm/roleModel.ts";
const stats={health:200000,stamina:{effective:10000},spell_power:1000,versatility:0,versatility_damage_taken_bonus:0,versatility_healing_done_bonus:0,
 spell_crit:{value:0,rating_normalized:0},spell_haste:{value:0,rating_normalized:0}};
const delta={gain:100,haste:44,crit:46,versatility:54};
assert.equal(ratingPercent(40),39);
assert.equal(modelChange({stats,spec:1468},"healer",delta).before,3900);
assert(Math.abs(modelChange({stats,spec:1468},"healer",delta).after-4290*1.01**3)<1e-6);
assert(Math.abs(modelChange({stats,spec:66},"tank",delta).after-202000/0.995)<1e-6);
assert.equal(modelChange({stats,spec:0},"healer",delta),undefined);
console.log("PASS direct spell throughput, magic EHP, rating penalties and missing spec");
import {otherSources,dungeonPriority,actionList} from "../lib/wow/gearFarm/itinerary.ts";
const t={itemId:5,name:"X",itemLevel:311,evidence:{},slotType:"HEAD",encounterId:1,encounterName:"A",verification:"simulated",deltaDps:10,deltaPercent:1,marginPercent:0.1};
const a={id:"one",name:"First",group:"dungeon",access:"level_condition_met",targets:[t,{...t,itemLevel:315}]};
const b={...a,id:"two",name:"Second",targets:[t,{...t,itemId:6}]};
assert.deepEqual(dungeonPriority([a,b]).map(x=>x.count),[2,1]);
assert.deepEqual(dungeonPriority([a,b],[5]).map(x=>x.activity.id),["two"]);
assert.deepEqual(otherSources([a,b,{...b,name:"locked",access:"gear_locked"}],"one",t),["Second · A"]);
assert.equal(actionList({activities:[a],plan:{route:["one"],items:[{activityId:"one",target:t}]}},[5],false,String,()=>""),"");
console.log("PASS distinct useful drops, alternate sources and tracked actions");
import {highWatermark} from "../lib/wow/gearFarm/resources.ts";
const marks={0:{character:301,account:350},9:{character:302,account:340},10:{character:303,account:310}};
for (const slot of ["FINGER_1","FINGER_2"]) {
  const mark=highWatermark(marks,slot,11);
  assert.deepEqual(upgradeSteps(data,1,{hero:20},mark).map(x=>x.upgrade.cost),[0,20]);
  assert.deepEqual(upgradeSteps(data,1,{},mark).map(x=>x.upgrade.cost),[0]);
}
for (const slot of ["TRINKET_1","TRINKET_2"])
  assert.deepEqual(upgradeSteps(data,1,{},highWatermark(marks,slot,12)).map(x=>x.upgrade.cost),[0,0]);
assert.deepEqual(upgradeSteps(data,1,{},highWatermark(marks,"HEAD",1)),[]);
assert.equal(highWatermark(marks,"MAIN_HAND",13),0);
console.log("PASS exported paired thresholds, paid ranks above threshold and no account discount inference");

// Character-only complete weapon sets. A single high hand must never waive both costs.
const handMarks=(levels)=>Object.fromEntries(Object.entries(levels).map(([id,character])=>[id,{character,account:360}]));
const weaponCases=[
  [{13:303},"MAIN_HAND",21,0], [{16:303},"OFF_HAND",23,0], [{14:303},"MAIN_HAND",13,0],
  [{14:303,15:302},"OFF_HAND",13,302], [{13:302,16:303},"MAIN_HAND",21,302],
  [{13:303,16:302},"OFF_HAND",14,302], [{12:302,14:303,15:303},"MAIN_HAND",17,302],
  [{13:303,16:303},"MAIN_HAND",17,0], [{12:303},"OFF_HAND",23,303],
  [{12:303},"MAIN_HAND",15,303], [{12:303},"MAIN_HAND",26,0],
  [{12:303},"OFF_HAND",17,0], [{12:303},"MAIN_HAND",14,0], [{12:303},"OFF_HAND",21,0],
  [{12:0,14:301,15:303,13:302,16:303},"OFF_HAND",22,302],
  [{12:303.5,13:3000,16:302},"MAIN_HAND",13,0],
];
for(const [levels,slot,kind,expected] of weaponCases){
  const level=highWatermark(handMarks(levels),slot,kind);
  assert.equal(level,expected);
  assert.deepEqual(upgradeSteps(data,1,{hero:40},level).map(s=>s.upgrade.cost),
    expected===303?[0,0]:expected===302?[0,20]:[20,40]);
}
console.log("PASS 16 weapon set boundaries with per-rank crest costs, incomplete pairs, ambiguous slots and malformed marks");
