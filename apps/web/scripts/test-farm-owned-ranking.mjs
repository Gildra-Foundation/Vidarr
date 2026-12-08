import assert from "node:assert/strict";
import {selectFarmPlans} from "../lib/wow/gearFarm/loadouts.ts";

function measured(route,gain,costCopper=0){
  const dps=126525+gain;
  return {plan:{route,costCopper,dps,deltaDps:gain,deltaPercent:100*gain/126525,marginPercent:1.5},
    measurement:{engine:"SimulationCraft",iterations:100,confidence:95,dps,dpsError:650}};
}
const bag=measured(["inventory"],8429);
const dungeon=measured(["dungeon"],8455);
const purchase=measured([],8455,10000);
for(const rival of [dungeon,purchase]){
  for(const rows of [[bag,rival],[rival,bag]]){
    const ranked=selectFarmPlans(rows,{});
    assert.equal(ranked.winner,bag);
    assert.equal(ranked.alternatives.fast,bag.plan);
    assert.equal(ranked.alternatives.cheap,bag.plan);
    assert.equal(ranked.alternatives.dps,rival.plan);
    assert.equal(selectFarmPlans(rows,{objective:"dps"}).winner,rival);
  }
}
const clear=measured(["dungeon"],11900);
assert.equal(selectFarmPlans([clear,bag],{}).winner,clear);
const joint=measured(["inventory","dungeon"],12500);
assert.equal(selectFarmPlans([clear,joint],{}).winner,joint);
assert.equal(selectFarmPlans([clear,joint],{}).alternatives.fast,joint.plan);
const vault=measured(["personal-vault"],8429);
assert.equal(selectFarmPlans([vault,dungeon],{}).winner,dungeon);
const uncertain=measured(["inventory"],100);
assert.equal(selectFarmPlans([uncertain,dungeon],{}).alternatives.fast,dungeon.plan);
for(const change of [{engine:"another"},{iterations:750},{confidence:90}]){
  const other={...bag,measurement:{...bag.measurement,...change}};
  assert.equal(selectFarmPlans([other,dungeon],{}).winner,dungeon);
}
console.log("PASS inventory adds zero visits, uncertain paid and dungeon gains, explicit max DPS and distinct Vault");
