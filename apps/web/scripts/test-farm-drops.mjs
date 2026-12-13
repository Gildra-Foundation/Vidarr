import assert from "node:assert/strict";
import { seasonDrop } from "../lib/wow/gearFarm/drops.ts";
const levels = {615:[279,282,285,289,292,295],616:[292,295,298,302,305,308],617:[305,308,311,315,318,322],618:[318,321,324,328,331,334]};
const tracks = {}, bonuses = {};
for (const [id,values] of Object.entries(levels)) {
  tracks[id]=values.map((itemLevel,i)=>{
    const bonusId=Number(id)*10+i;
    const upgrade={bonusId,itemLevel,group:Number(id),level:i+1,seasonId:37};
    bonuses[bonusId]={id:bonusId,itemLevel:{amount:itemLevel,squishEra:2},upgrade};
    return upgrade;
  });
}
for(const [id,amount] of [[13661,259],[13354,276],[13848,344]]) bonuses[id]={id,itemLevel:{amount,squishEra:2}};
const source={instanceId:1322,encounterId:77};
const item={itemClass:4,sources:[source,{instanceId:-1,encounterId:1322},{instanceId:-32,encounterId:1322}]};
const data={tracks,bonuses,items:new Map([[1,item]]),instances:new Map([-1,-32,1322,1320,1317].map(id=>[id,{encounters:[{id:id<0?1322:77,itemSequenceLevel:1}]}]))};
const get=(difficulty,difficultyId,mythicKeyLevel,instance=1322,access="level_condition_met")=>seasonDrop(data,
  {group:instance===1322?"dungeon":"raid",difficulty,difficultyId,mythicKeyLevel,journalInstanceId:instance,access},77,1,90);
for(const [mode,id,level] of [["normal",1,259],["heroic",2,276],["mythic",23,292]]) assert.equal(get(mode,id).expectedLevel,level);
for(const [key,level] of [[2,295],[3,295],[4,298],[5,302],[6,305],[7,305],[8,308],[9,308],[10,311],[20,311]]) assert.equal(get("mythic-plus",8,key).expectedLevel,level);
assert(!get("mythic-plus",8,1)); assert(!get("mythic-plus",8,4,1322,"gear_locked"));
assert(!get("normal",14,undefined,1320));
source.instanceId=1320;
for(const [mode,id,level] of [["raid-finder",17,279],["normal",14,292],["heroic",15,305],["mythic",16,318]]) assert.equal(get(mode,id,undefined,1320).expectedLevel,level);
data.instances.get(1320).encounters[0].itemSequenceLevel=4;
source.veryRare=true;
assert.equal(get("mythic",16,undefined,1320).expectedLevel,344);
assert.equal(get("heroic",15,undefined,1320).expectedLevel,322);
source.instanceId=1317;source.veryRare=false;
assert.equal(get("world",17,undefined,1317).expectedLevel,279);
tracks[615][0].seasonId=36;
assert(!get("world",17,undefined,1317));
console.log("PASS dungeon, key bands, raid, rare, world, wrong season, source and access gates");
const {matchesFarmSpec} = await import("../lib/wow/gearFarm/drops.ts");
const itemWith = id => ({stats:[{id,alloc:123}]});
assert(!matchesFarmSpec(72,itemWith(73)));
assert(!matchesFarmSpec(72,itemWith(5)));
assert(matchesFarmSpec(72,itemWith(74)));
assert(matchesFarmSpec(72,{stats:[]}));
assert(!matchesFarmSpec(72,{specs:[71]}));
assert(matchesFarmSpec(1480,itemWith(5)));
assert(matchesFarmSpec(263,itemWith(3)));
console.log("PASS off-spec primaries, explicit spec lists, hybrid stats and statless effects");
