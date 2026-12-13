// Inputs are private. Export only spell choices, numeric deltas and simulations.
import assert from "node:assert/strict";
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {healingTrial,holySpellIds} from "../lib/wow/gearFarm/healing.ts";
import {holyTalents} from "../lib/wow/gearFarm/holyTalents.ts";
import {healingDecision} from "../lib/wow/gearFarm/healingComparison.ts";
import {routeTarget} from "../lib/wow/gearFarm/itinerary.ts";
import {modelChange,holyEchoRate} from "../lib/wow/gearFarm/roleModel.ts";

const [folder,snapshot,search,statistics]=process.argv.slice(2);
const read=file=>JSON.parse(readFileSync(file,"utf8"));
const {armory}=read(snapshot);
assert.equal(armory.activeSpecializationId,257);
const holy=holyTalents(armory.activeTalentLoadout);
assert.deepEqual(holy,[2050,393870,1246517,1247166,1250562,1250565]);
const profile=read(new URL("../tests/farm-upgrades/healer-profiles.json",import.meta.url)).find(x=>x.spec===257);
const stats=read(statistics);
const {rating_normalized,rating_bonus,value}=stats.mastery;
const mastery={rating_normalized,rating_bonus,value};
const targets=read(search).activities.flatMap(a=>a.targets.filter(t=>t.roleGain));
assert.equal(targets.length,profile.options.length);
const rows=targets.map((t,i)=>{
  const {item,old,slot,delta}=profile.options[i];
  assert.deepEqual([item,old,slot],[t.itemId,t.currentItemId,t.slotType]);
  const change=(t.stats.mastery_rating??0)-(t.currentItem.stats.mastery_rating??0);
  assert.equal(change,t.roleGain.mastery);
  const model=modelChange({spec:257,holy,stats},"healer",{...delta,mastery:change});
  assert.deepEqual(t.roleGain.model,JSON.parse(JSON.stringify(model)));
  const decision=healingDecision(model,change);
  assert.equal(routeTarget(t),decision.eligible);
  return {item,old,slot,change,model,decision};
});
const grid=[];
for(const talents of [[],[2050],[596],[596,2050],[596,2050,1246517],holy,holySpellIds])
  for(const haste of [.5,.75,1,1.05,1.13,1.25,1.5,2,2.5,5])
    for(const crit of [0,.25,.95,1])for(const party of [false,true]){
      const rating=[0,918,1380,1841,2300,2760,3681][Math.floor(grid.length/80)];
      const trial=healingTrial(257,{power:2400,vers:.08,haste,crit,echo:holyEchoRate(rating)},party,talents);
      grid.push({rating,haste,crit,party,trial});
    }
writeFileSync(join(folder,"echo.json"),JSON.stringify({mastery,rows,grid})+"\n");
console.log("PASS",rows.length,"swaps",grid.length,"controls",rows.filter(t=>t.decision.eligible).map(t=>t.item));
