import assert from "node:assert/strict";
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {routeTarget,dungeonPriority} from "../lib/wow/gearFarm/itinerary.ts";
import {healingDecision} from "../lib/wow/gearFarm/healingComparison.ts";
import {rankRoleTargets} from "../lib/wow/gearFarm/role.ts";

// Bind the current per-item measurements to the original paired variants.
const root=process.argv[2];
const profiles=JSON.parse(readFileSync(join(root,"healer-swaps.json")));
const reference=JSON.parse(readFileSync(new URL("../tests/farm-upgrades/healer-control.json",import.meta.url)));
assert.deepEqual(profiles.find(p=>p.spec===264).measured.filter(t=>reference.some(r=>r.itemId===t.itemId)),reference);
const cases=JSON.parse(readFileSync(join(root,"conditions.json")));
const holy=JSON.parse(readFileSync(join(root,"echo.json")));
const rows=profiles.flatMap(({spec,measured})=>{
  const choices=measured.map((t,i)=>{
    const row=spec===257?holy.rows[i]:cases.profiles.find(p=>p.spec===spec).rows[i];
    const actual=spec===257?[row.item,row.old,row.slot,row.change]:[row.itemId,row.currentItemId,row.slotType,row.roleGain.mastery];
    assert.deepEqual(actual,[t.itemId,t.currentItemId,t.slotType,t.roleGain.mastery]);
    const model=spec===257?row.model:row.roleGain.model;
    for(const key of ["spell","before","after","percent"])assert.equal(model[key],t.roleGain.model[key]);
    assert(!routeTarget({...t,verification:"variant_verified"}),"Stale trial was admitted");
    return {...t,roleGain:{...t.roleGain,model},verification:"variant_verified"};
  });
  const sorted=[...choices].sort(rankRoleTargets);
  return choices.map(t=>{
    const {itemId,slotType}=t;
    const listed=dungeonPriority([{group:"dungeon",access:"level_condition_met",id:"control",targets:[t]}]).length===1;
    const eligible=routeTarget(t);
    assert.equal(eligible,listed);
    const first=sorted.find(r=>r.slotType===slotType);
    if(eligible)assert(routeTarget(first));
    const decision=healingDecision(t.roleGain.model,t.roleGain.mastery);
    assert.equal(decision.eligible,listed);
    return {spec,itemId,slotType,listed,decision,firstInSlot:first.itemId};
  });
});
const counts={baseline:rows.filter(r=>r.decision.baseline==="gain").length,listed:rows.filter(r=>r.listed).length};
assert.equal(rows.length,72);
assert.deepEqual(counts,{baseline:55,listed:30});
writeFileSync(join(root,"healer-routes.json"),JSON.stringify({version:2,counts,rows},null,2)+"\n");
console.log("PASS healer routes",counts);
