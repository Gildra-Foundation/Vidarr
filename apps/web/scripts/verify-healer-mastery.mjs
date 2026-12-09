// Take private captures as input. Output only numeric models and fixed trial metadata.
import assert from "node:assert/strict";
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {healingBooks,healingTrial} from "../lib/wow/gearFarm/healing.ts";
import {healingDecision} from "../lib/wow/gearFarm/healingComparison.ts";
import {masteryScenarios} from "../lib/wow/gearFarm/healingMastery.ts";
import {routeTarget,dungeonPriority} from "../lib/wow/gearFarm/itinerary.ts";
import {masteryFixtures} from "../tests/farm-upgrades/masteryFixtures.ts";
import {hasAtonement} from "../lib/wow/gearFarm/holyTalents.ts";

const [folder,armoryFolder]=process.argv.slice(2);
assert(folder&&armoryFolder);
const read=file=>JSON.parse(readFileSync(file,"utf8"));
const profiles=[],grid=[];
for(const spec of [65,105,256,264,270,1468]){
  const live=read(join(folder,"control"+spec+".json"));
  const {armory}=read(join(armoryFolder,"role"+spec+".json"));
  assert.equal(armory.activeSpecializationId,spec);
  assert.equal(hasAtonement(armory.activeTalentLoadout),spec===256);
  const stats=read(join(folder,spec+".json"));
  const fixtures=masteryFixtures(spec);
  const targets=live.activities.flatMap(a=>a.targets.filter(t=>t.roleGain));
  assert.equal(live.role,"healer");
  assert.equal(targets.length,fixtures.length);
  const rows=targets.map((t,i)=>{
    const f=fixtures[i];
    assert.deepEqual([t.itemId,t.currentItemId,t.slotType,t.verification],[f.itemId,f.currentItemId,f.slotType,f.verification]);
    assert.deepEqual(t.roleGain,JSON.parse(JSON.stringify(f.roleGain)));
    const {inputs}=t.roleGain.model.sensitivity;
    assert.deepEqual([inputs.health,inputs.rating,inputs.value,inputs.bonus],
      [stats.health,stats.mastery.rating_normalized,stats.mastery.value,stats.mastery.rating_bonus]);
    assert.equal(t.roleGain.mastery,(t.stats.mastery_rating??0)-(t.currentItem.stats.mastery_rating??0));
    const decision=healingDecision(t.roleGain.model,t.roleGain.mastery);
    assert.equal(decision.eligible,routeTarget(t));
    assert.equal(decision.eligible,dungeonPriority([{group:"dungeon",access:"level_condition_met",targets:[t]}]).length===1);
    return {...f,decision};
  });
  profiles.push({spec,rows});
  const data=rows[0].roleGain.model.sensitivity;
  for(const [mastery] of masteryScenarios(data.inputs,0)){
    for(const haste of [.5,.75,1,1.05,1.25,1.5,2,2.5,5])for(const crit of [0,.25,1])for(const party of [false,true]){
      const trial=healingTrial(spec,{power:2400,vers:.08,haste,crit,mastery},party);
      grid.push({spec,haste,crit,party,trial});
    }
  }
}
writeFileSync(join(folder,"conditions.json"),JSON.stringify({profiles,grid,books:healingBooks})+"\n");
console.log("PASS",profiles.map(p=>[p.spec,p.rows.length,p.rows.filter(r=>r.decision.eligible).length]),grid.length);
