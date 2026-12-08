import assert from "node:assert/strict";
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {routeTarget,dungeonPriority} from "../lib/wow/gearFarm/itinerary.ts";
import {healingComparison} from "../lib/wow/gearFarm/healingComparison.ts";
import {rankRoleTargets} from "../lib/wow/gearFarm/role.ts";

// Replay the original per-item predictions through the production route filter.
const root=process.argv[2];
const profiles=JSON.parse(readFileSync(join(root,"healer-swaps.json")));
const reference=JSON.parse(readFileSync(new URL("../tests/farm-upgrades/healer-control.json",import.meta.url)));
assert.deepEqual(profiles.find(p=>p.spec===264).measured.filter(t=>reference.some(r=>r.itemId===t.itemId)),reference);
const rows=profiles.flatMap(({spec,measured})=>{
  const choices=measured.map(t=>({...t,verification:"variant_verified"}));
  const sorted=[...choices].sort(rankRoleTargets);
  return choices.map(t=>{
    const {itemId,slotType}=t;
    const listed=dungeonPriority([{group:"dungeon",access:"level_condition_met",id:"control",targets:[t]}]).length===1;
    const eligible=routeTarget(t);
    assert.equal(eligible,listed);
    const first=sorted.find(r=>r.slotType===slotType);
    if(eligible)assert(routeTarget(first));
    return {spec,itemId,slotType,listed,reason:healingComparison(t.roleGain.model.trials),firstInSlot:first.itemId};
  });
});
const counts=Object.fromEntries(["gain","both","single","party","flat","unknown"].map(key=>[key,rows.filter(r=>r.reason===key).length]));
assert.equal(rows.length,72);
assert.equal(rows.filter(r=>r.listed).length,59);
writeFileSync(join(root,"healer-routes.json"),JSON.stringify({counts,rows},null,2)+"\n");
console.log("PASS healer routes",counts);
