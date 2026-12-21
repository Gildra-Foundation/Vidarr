// Recompute the fixed Retail gear comparisons and boundary workloads from
// anonymous ratings. The rational-clock verifier uses the same inputs.
import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { healingBooks, healingTrial } from "../lib/wow/gearFarm/healing.ts";
import { modelChange } from "../lib/wow/gearFarm/roleModel.ts";

const output = process.argv[2];
const profiles = JSON.parse(readFileSync(new URL("../tests/farm-upgrades/healer-profiles.json", import.meta.url)));
const original = JSON.parse(readFileSync(join(output, "healer-swaps-before.json")));
const edges = [];
const hasteValues = [.5,.75,1,1.05,1.1,1.125,1.15,1.2,1.25,1.3,1.35,1.4,1.5,1.6,1.75,2,2.5,3,4,5];
assert.equal(profiles.length,7);
assert.equal(original.length,profiles.length);
for (const [i,{spec,stats,options}] of profiles.entries()) {
  const {measured} = original[i];
  assert.equal(original[i].spec, spec);
  assert.equal(measured.length,options.length);
  for (const [j,{slot,item,old,delta}] of options.entries()) {
    const t = measured[j];
    assert.deepEqual([t.slotType,t.itemId,t.currentItemId],[slot,item,old]);
    for (const [key,x] of Object.entries(delta)) assert.equal(t.roleGain[key], x);
    const model = modelChange({spec,stats},"healer",delta);
    assert.equal(model.trials.length,2);
    for(const k of ["before","after","percent","spell"]) assert.equal(model[k],t.roleGain.model[k]);
    t.roleGain.model=model;
  }
  for(const haste of hasteValues) for(const party of [false,true]) {
    const factors={power:stats.spell_power,crit:stats.spell_crit.value/100,vers:stats.versatility_healing_done_bonus/100,haste};
    edges.push({spec,haste,party,factors,trial:healingTrial(spec,factors,party)});
  }
}
assert.equal(edges.length,280);
const save=(name,data)=>writeFileSync(join(output,name+".json"),JSON.stringify(data,null,2)+"\n");
save("healer-books",healingBooks);
save("healer-boundaries",edges);
save("healer-profiles",profiles);
save("healer-swaps",original);
console.log("PASS 7 profiles, 72 swaps, 280 timing checks");
