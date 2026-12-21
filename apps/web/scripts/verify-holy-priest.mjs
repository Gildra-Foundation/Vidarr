// Read private captures locally. Persist only reviewed numeric measurements.
import {readFileSync,writeFileSync} from "node:fs";
import {holySpellIds,healingTrial} from "../lib/wow/gearFarm/healing.ts";
import {holyTalents} from "../lib/wow/gearFarm/holyTalents.ts";
import {healingComparison,healingDecision} from "../lib/wow/gearFarm/healingComparison.ts";
import {routeTarget} from "../lib/wow/gearFarm/itinerary.ts";
import {modelChange} from "../lib/wow/gearFarm/roleModel.ts";
import assert from "node:assert/strict";
const [directory,characterFile,resultFile,statistics]=process.argv.slice(2);
assert(directory&&characterFile&&resultFile,"Pass output folder, local armory capture and search result");
const d=directory+"/";
const stats=JSON.parse(readFileSync(statistics??d+"257.json"));
const {rating_normalized,rating_bonus,value}=stats.mastery;
const mastery={rating_normalized,rating_bonus,value};
const profile=JSON.parse(readFileSync(new URL("../tests/farm-upgrades/healer-profiles.json",import.meta.url))).find(r=>r.spec===257);
const {armory}=JSON.parse(readFileSync(characterFile));
const talents=holyTalents(armory.activeTalentLoadout);
assert.equal(armory.activeSpecializationId,257);
assert.deepEqual(talents,[2050,393870,1246517,1247166,1250562,1250565]);
const r=JSON.parse(readFileSync(resultFile));
const rows=r.activities.flatMap(a=>a.targets.filter(t=>t.roleGain).map(t=>{
 const p=profile.options.find(x=>t.itemId===x.item&&t.slotType===x.slot&&t.currentItemId===x.old);
 assert(p);
 const change=(t.stats.mastery_rating??0)-(t.currentItem.stats.mastery_rating??0);
 assert.equal(t.roleGain.mastery,change);
 const m=modelChange({spec:257,holy:talents,stats},"healer",{...p.delta,mastery:change});
 const decision=healingDecision(m,change);
 assert.equal(routeTarget(t),decision.eligible);
 assert.deepEqual(t.roleGain.model,JSON.parse(JSON.stringify(m)));
 return {item:t.itemId,slot:t.slotType,old:t.currentItemId,delta:p.delta,change,decision,model:m,result:healingComparison(m.trials),eligible:routeTarget(t)};
}));
assert.equal(rows.length,11);
const edges=[];
for(const holy of [[],[2050],[596],[596,2050],[596,2050,1246517],talents,holySpellIds]){
 for(const haste of [.5,.75,1,1.05,1.13,1.25,1.5,2,2.5,5])for(const crit of [0,.25,.95,1])for(const group of [false,true]){
  const stats={power:2400,vers:.08,haste,crit};
  edges.push({stats,group,trial:healingTrial(257,stats,group,holy)});
 }
}
writeFileSync(d+"holy-comparisons.json",JSON.stringify({talents,mastery,rows},null,2)+"\n");
writeFileSync(d+"holy-grid.json",JSON.stringify(edges)+"\n");
console.log(rows.map(r=>[r.item,r.result,r.eligible]),edges.length);
