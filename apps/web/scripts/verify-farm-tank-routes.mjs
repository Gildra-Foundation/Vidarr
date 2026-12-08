// Feed sanitized measurements from the two native scenarios to the actual
// route selector, including a separate, deliberately unequipped-neck set.
import assert from "node:assert/strict";
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {compareTankDamage} from "../lib/wow/gearFarm/tankComparison.ts";
import {dungeonPriority,routeTarget} from "../lib/wow/gearFarm/itinerary.ts";
import {tankReading} from "../lib/wow/gearFarm/tank.ts";

const output=process.argv[2];
assert(output,"Specify the evidence directory");
const rows=[];
for(const [file,specs] of [["tank-swaps",[66,73,104,250,268,581]],["tank-extra-swaps",[66,104,250,268,581]]]){
  const extra=file==="tank-extra-swaps";
  const controls=JSON.parse(readFileSync(join(output,file+".json")));
  assert.deepEqual(controls.map(c=>c.spec).sort((a,b)=>a-b),specs);
  for(const {spec,checked,measured} of controls){
    assert.equal(checked.executions,extra?4:6);
    assert.equal(measured.length,extra?1:2);
    const activity={id:"probe",access:"level_condition_met",group:"dungeon",targets:measured};
    let useful=0;
    for(const t of measured){
      assert.equal(t.roleGain.metric,"stamina");
      assert.deepEqual(t.tank.map(z=>z.before.profile).sort(),["magic","melee"]);
      if(extra){
        assert.equal(t.currentItemId,0);
        assert.equal(t.slotType,"NECK");
        assert.equal(t.itemId,251142);
      }
      const encounters=t.tank.map(z=>{
        for(const tank of [z.before,z.after])tankReading({engine:z.engine,tank,iterations:750,fightLengthSeconds:120},z.before.profile,750);
        return {profile:z.before.profile,...compareTankDamage(z)};
      });
      const eligible=routeTarget(t);
      assert.equal(eligible,encounters.every(e=>["lower","uncertain"].includes(e.kind)));
      if(eligible)useful++;
      rows.push({spec,extra,itemId:t.itemId,slot:t.slotType,eligible,encounters});
    }
    assert.equal(dungeonPriority([activity])[0]?.count??0,useful);
  }
}
assert.deepEqual(rows.filter(r=>!r.extra&&!r.eligible).map(r=>[r.spec,r.itemId]),[[268,159327],[581,159327]]);
writeFileSync(join(output,"role-route-check.json"),JSON.stringify(rows,null,2)+"\n");
console.log("PASS route replay for 12 equipped swaps and 5 additional controls");
