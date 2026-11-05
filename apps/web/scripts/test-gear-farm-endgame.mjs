import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {resolveRewardBonusTrees,resolveLevelingRewardBonusTrees} from '../lib/wow/gearFarm/rewardGeneration.ts';
import {endgameGroupBonus,fairFarmProbes} from '../lib/wow/gearFarm/endgame.ts';
import {sourceRewardPhases,sourceRewardItemLevel,contextFor} from '../lib/wow/gearFarm/rewards.ts';
import {farmAccess,raidFarmRules,mythicFarmRules,endgameFarmRules} from '../lib/wow/gearFarm/rules.ts';
const data=JSON.parse(readFileSync(new URL('../data/wow/gear-farm-rewards.json',import.meta.url),'utf8')),t=data.tables;
const groups={};for(const row of t.ItemCreationContext)(groups[row.ItemCreationContextGroupID]??=[]).push(row.ItemContext);
const phase=sourceRewardPhases([13663])[0];
function resolve(itemId,inventoryType,encounterId,contextId,keyLevel,extra={}){
 const roots=t.ItemXBonusTree.filter(row=>row.ItemID===itemId).map(row=>row.ItemBonusTreeID);
 return resolveRewardBonusTrees({rootTreeIds:roots,inventoryType,contextId,trees:t.ItemBonusTree,nodes:t.ItemBonusTreeNode,contextGroups:groups,
 overrides:t.ChallengeModeItemBonusOverride,evaluateTimeEvent:id=>phase.get(id)??'unknown',
 endgame:{keyLevel,selectGroup:node=>endgameGroupBonus({node,contextId,keyLevel,encounterId,rootTreeIds:roots,entries:t.ItemBonusListGroupEntry})},...extra});
}
const roster=mythicFarmRules(10);
assert.equal(roster.length,8);assert.equal(new Set(roster.map(row=>row.slug)).size,8);
assert(!roster.some(row=>row.slug==='windrunner-spire'),'Prior-season dungeons must not enter the active M+ roster');
assert(roster.some(row=>row.slug==='altar-of-fangs')&&roster.some(row=>row.slug==='temple-of-sethraliss'));
for(const rule of [...raidFarmRules,...roster,endgameFarmRules.find(row=>row.difficulty==='raid-finder')]){
 assert.equal(farmAccess(rule,81,500),'level_locked');
 assert.equal(farmAccess(rule,90,500),'level_condition_met');
 assert.equal(farmAccess(rule,90,1),rule.difficulty==='raid-finder'?'gear_locked':'level_condition_met','Manual groups have no invented item-level gate');
}
for(const key of [1,11,2.5,NaN])assert.throws(()=>mythicFarmRules(key),/invalid_plan_request/);
for(const [difficultyId,contextId,expected] of [[14,3,295],[17,4,282],[15,5,308],[16,6,321]]){
 const map=t.MapDifficulty.find(row=>row.MapID===3004&&row.DifficultyID===difficultyId);
 assert.equal(contextFor(map,90),contextId,'Raid context comes from verified Difficulty data, never the Normal-dungeon context');
 const variant=resolve(268196,14,2874,contextId);assert.equal(variant.state,'resolved');
 assert.equal(sourceRewardItemLevel(variant.bonusIds,map,90),expected);
 assert.equal(sourceRewardItemLevel(variant.bonusIds,map,81),null);
 assert(variant.bonusIds.includes(6652),'Ordinary no-tertiary source branch is used, not every random branch');
}
for(const [key,expected] of [[2,295],[3,295],[4,298],[5,302],[6,305],[7,305],[8,308],[9,308],[10,311]]){
 const map=t.MapDifficulty.find(row=>row.DifficultyID===8&&row.MapID===2813);assert.equal(contextFor(map,90),16);
 const variant=resolve(251142,10,2688,16,key);assert.equal(variant.state,'resolved');
 assert.equal(sourceRewardItemLevel(variant.bonusIds,map,90),expected,`Correct end-of-run rank for +${key}, without Vault or upgrades`);
}
const unsupported=resolve(268202,17,2895,6);assert.equal(unsupported.state,'unresolved','Rare/special trees cannot inherit ordinary raid drop rank');
assert.equal(resolve(251142,10,2688,16,undefined).state,'unresolved');
assert.equal(resolve(251142,10,2688,16,10,{contextGroups:{}}).state,'unresolved');
const bare={rootTreeIds:[5996],inventoryType:14,contextId:3,trees:t.ItemBonusTree,nodes:t.ItemBonusTreeNode,contextGroups:groups,overrides:t.ChallengeModeItemBonusOverride,evaluateTimeEvent:()=>true};
assert.equal(resolveLevelingRewardBonusTrees(bare).state,'unresolved','Endgame evidence cannot silently weaken the leveling-only contract');
const unfair=Array.from({length:150},(_,i)=>({activity:{id:'normal'},id:i})).concat(...['raid','mythic-a','mythic-b'].map(id=>Array.from({length:20},(_,i)=>({activity:{id},id:i}))));
const fair=fairFarmProbes(unfair,96);assert.equal(fair.length,96);assert.deepEqual(fair.slice(0,4).map(row=>row.activity.id),['normal','raid','mythic-a','mythic-b']);
assert.equal(new Set(fair.filter(row=>row.activity.id==='normal').map(row=>row.id)).size,36);
assert.deepEqual(fairFarmProbes([],96),[]);
console.log(JSON.stringify({status:'passed',checks:['same-build journal and difficulty projection','8 seasonal dungeons','raid four contexts and item levels','M+2..10 end-of-run source ranks','level and queue access','no invented manual-group ilvl gate','ordinary variant only','rare/unknown proof rejected','no leveling contract relaxation','fair source budget']}));

// Regression from actual public raid preview/native metadata. This bridges
// only the independently proven legacy squish of the BASE control. Neither
// the source reward nor the full-character simulation input is rewritten.
const {matchesFarmModernReference}=await import('../lib/wow/gearFarm/rewards.ts');
const plate={tooltip:{blocks:[{type:'item_variants',entries:[{stats:[{type:74,allocation:5259},{type:7,allocation:7889},{type:36,allocation:4736},{type:49,allocation:2264}]}]}]}};
const reference={offer:{itemId:268224,contextId:0,bonusIds:[13663],modifiers:[]},itemLevel:219,requiredLevel:90,
 stats:[{type:'INTELLECT',value:65},{type:'STRENGTH',value:65},{type:'STAMINA',value:1005},{type:'HASTE_RATING',value:72},{type:'MASTERY_RATING',value:35}]};
const native={itemId:268224,itemLevel:48,requiredLevel:90,inventoryType:7,itemClassId:4,itemSubclassId:4,quality:4,stats:{haste_rating:13,mastery_rating:6,stamina:15,strint:10}};
assert(matchesFarmModernReference(plate,reference,native));
for(const bad of [{...native,itemLevel:47},{...native,itemId:268229},{...native,stats:{...native.stats,stamina:14}}])assert(!matchesFarmModernReference(plate,reference,bad));
assert(!matchesFarmModernReference(plate,{...reference,itemLevel:218},native));
assert(!matchesFarmModernReference(plate,{...reference,stats:[...reference.stats.slice(0,4),{type:'MASTERY_RATING',value:34}]},native));
assert(!matchesFarmModernReference(plate,{...reference,weapon:{minDamage:1,maxDamage:2,dps:1,speedSeconds:2}},native),'No weapon damage proof is fabricated');
assert(!matchesFarmModernReference({tooltip:{blocks:[]}},reference,native));
console.log(JSON.stringify({status:'passed',checks:['actual 219->48 base-control squish','native budget at48 AND Blizzard budget at219 agree','arbitrary mismatch and missing budgets rejected','source rewards and DPS inputs unchanged','weapon bridge rejected without damage proof']}));
