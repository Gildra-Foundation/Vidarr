import assert from "node:assert/strict";
import {healingBooks,healingTrial} from "../lib/wow/gearFarm/healing.ts";
const stats={power:2400,haste:1.13,crit:.2,vers:.08};
assert.equal(Object.keys(healingBooks).length,7);
for(const id of Object.keys(healingBooks))for(const group of [false,true]) {
  const x=healingTrial(id,stats,group);
  assert.deepEqual(x,healingTrial(id,stats,group));
  assert.equal(x.incoming,group?3960000:480000);
  assert(Math.abs(x.healed+x.absorbed+x.deficit-x.incoming)<1e-6);
  assert(x.mana>=0&&x.mana<=100&&x.spent<=100+x.seconds*.5);
  assert(x.healed>0&&x.hps>0&&x.overheal>=0);
  assert(Object.keys(x.casts).length>=2);
  assert.equal(x.absorbed>0,["256","257"].includes(id));
  assert.equal(x.periodic>0,["105","1468","270","264"].includes(id));
  for(const s of healingBooks[id])if(s.cd)assert((x.casts[s.id]??0)<=(s.charges??1)+Math.floor(x.seconds/s.cd));
}
assert.equal(healingTrial(257,{...stats,haste:NaN},true),undefined);
assert.equal(healingTrial(73,stats,false),undefined);
const base={power:1,haste:1,crit:0,vers:0};
const control=healingTrial(256,base,false);
assert.equal(control.casts[17],4);
assert(Math.abs(control.absorbed-4*4.638)<1e-7);
assert(Math.abs(control.healed-control.casts[2061]*6.82)<1e-8);
assert.equal(control.overheal,0);
console.log("PASS seven healing specs, two damage schedules, cast limits, periodic effects, shields, mana and damage conservation");
import {readFileSync} from "node:fs";
import {healingComparison} from "../lib/wow/gearFarm/healingComparison.ts";
import {routeTarget,dungeonPriority} from "../lib/wow/gearFarm/itinerary.ts";
import {rankRoleTargets} from "../lib/wow/gearFarm/role.ts";
const controls=JSON.parse(readFileSync(new URL("../tests/farm-upgrades/healer-control.json",import.meta.url)))
  .map(t=>({...t,verification:"variant_verified"}));
const [both,single,party,safe]=controls;
const readings=t=>t.roleGain.model.trials;
assert.deepEqual(controls.map(t=>healingComparison(readings(t))),["both","single","party","gain"]);
assert.deepEqual(controls.map(routeTarget),[false,false,false,true]);
assert.equal([...controls].sort(rankRoleTargets)[0],safe);
const activity={id:"test",group:"dungeon",access:"level_condition_met",targets:controls};
assert.equal(dungeonPriority([activity])[0].count,1);
assert.deepEqual(dungeonPriority([activity],[safe.itemId]),[]);
assert(!routeTarget({...safe,roleGain:{metric:"intellect",gain:500}}));
assert(!routeTarget({...safe,verification:"scaling_unverified"}));
const trials=readings(safe);
assert.equal(healingComparison([...trials].reverse()),"gain");
assert.equal(healingComparison(trials.map(({base})=>({base,swap:base}))),"flat");
for(const invalid of [undefined,[],[trials[0]],[trials[1],trials[1]],[...trials,trials[0]]])
  assert.equal(healingComparison(invalid),"unknown");
for(const fields of [{hps:NaN},{hps:80000},{mana:101},{incoming:0},{deficit:-1},{targets:4},{seconds:181}]){
  const copy=structuredClone(safe);
  Object.assign(readings(copy)[1].swap,fields);
  assert(!routeTarget(copy));
}
console.log("PASS healer routes reject weaker, incomplete, duplicate, inconsistent and unmeasured scenarios");
