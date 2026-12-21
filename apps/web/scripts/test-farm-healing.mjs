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
import {masteryFixtures} from "../tests/farm-upgrades/masteryFixtures.ts";
const legacy=JSON.parse(readFileSync(new URL("../tests/farm-upgrades/healer-control.json",import.meta.url)))
  .map(t=>({...t,verification:"variant_verified"}));
assert(!legacy.some(routeTarget));
const controls=legacy.map(t=>masteryFixtures(264).find(row=>row.itemId===t.itemId));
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

// Independently computed with the rational-time priority queue. These seven
// schedules all disagreed with the old floating-point comparison rules.
const timingProfiles=JSON.parse(readFileSync(new URL("../tests/farm-upgrades/healer-profiles.json",import.meta.url)));
const schedules=[
  [65,0.75,true,{"20473":29,"19750":41,"82326":15},13153.207857669027],
  [105,1.05,false,{"774":3,"8936":18},11588.399017731153],
  [256,1.05,false,{"17":4,"2061":17},13041.29058385718],
  [257,1.25,false,{"17":4,"2061":13,"2060":5},14833.572436632749],
  [264,0.75,true,{"61295":27,"77472":14,"8004":26},12320.12620340547],
  [270,0.75,false,{"115151":2,"124682":4,"116670":8},4286.511924420129],
  [1468,0.75,false,{"366155":3,"361469":9},7878.82716585972],
];
for(const [spec,haste,group,casts,hps] of schedules){
  const {stats:s}=timingProfiles.find(p=>p.spec===spec);
  const x=healingTrial(spec,{power:s.spell_power,crit:s.spell_crit.value/100,vers:s.versatility_healing_done_bonus/100,haste},group);
  assert.deepEqual(x.casts,casts);
  assert(Math.abs(x.hps-hps)<1e-6);
}
console.log("PASS exact healing event order and endpoint casts for all seven specializations");

import {holyTalents} from "../lib/wow/gearFarm/holyTalents.ts";
import {modelChange} from "../lib/wow/gearFarm/roleModel.ts";
import {holySpellIds} from "../lib/wow/gearFarm/healing.ts";
assert.equal(holyTalents(""),null);
assert.equal(holyTalents("bad-code"),null);
assert.equal(healingTrial(256,stats,true,holySpellIds),undefined);
const holyProfile=timingProfiles.find(p=>p.spec===257);
const holyModel=holy=>modelChange({...holyProfile,holy},"healer",holyProfile.options[0].delta);
assert.equal(holyModel(null).trials,undefined);
const noTalents=healingTrial(257,stats,true,[]);
assert.deepEqual(noTalents.casts,healingTrial(257,stats,true).casts);
assert.equal(noTalents.splash,0);
const allHoly=healingTrial(257,stats,true,holySpellIds);
assert(allHoly.casts[596]>0&&allHoly.casts[2050]>3&&allHoly.splash>0);
assert(!healingTrial(257,stats,false,holySpellIds).casts[596]);
assert.equal(healingTrial(257,stats,false,holySpellIds).splash,0);
assert.equal(healingTrial(257,stats,true,[2050]).splash,0);
const lowPower={...stats,power:1000};
assert.equal(healingTrial(257,lowPower,true,[596,2050]).casts[2050],3);
assert.equal(healingTrial(257,lowPower,true,[596,2050,1246517]).casts[2050],5);
assert.deepEqual(healingTrial(257,stats,true,holySpellIds),allHoly);
const verifiedHoly=[2050,393870,1246517,1247166,1250562,1250565];
const withTalents=holyModel(verifiedHoly);
assert.equal(healingComparison(withTalents.trials),"single");
for(const patch of [{holyTalents:[]},{holyTalents:undefined},{splash:NaN},{splash:-1},{splash:1e10},
  {casts:{596:1}},{casts:{2050:-1}},{casts:{2061:1.5}},{casts:{123:2}},{holyTalents:[...verifiedHoly,2050]}]){
  const trials=structuredClone(withTalents.trials);
  Object.assign(trials[1].swap,patch);
  assert.equal(healingComparison(trials),"unknown");
}
console.log("PASS Holy priest talent isolation, cooldown reductions, group targets and saved trial consistency");

import {rollEcho} from "../lib/wow/gearFarm/healing.ts";
import {holyEchoRate} from "../lib/wow/gearFarm/roleModel.ts";
import {healingDecision} from "../lib/wow/gearFarm/healingComparison.ts";
const first=rollEcho(0,120);
assert.deepEqual(first,{next:2,until:4,interval:2,perTick:60});
assert.deepEqual(rollEcho(1,30,first),{next:2,until:6,interval:2,perTick:50});
assert.deepEqual(rollEcho(3,30,{...first,next:4}),{next:4,until:8,interval:2,perTick:30});
for(const n of [NaN,Infinity,-1,.1,9201])assert(Number.isNaN(holyEchoRate(n)));
for(const [rating,points] of [[0,8],[1380,38],[1840,47],[2300,55],[2760,62],[3680,74],[9200,134]])
  assert(Math.abs(holyEchoRate(rating)-points*.00908437)<1e-10);
const mastery={rating_normalized:918,rating_bonus:18.129244,value:25.39674};
const withEcho=(item,delta,stat=mastery)=>{
  const change={...holyProfile.options.find(p=>p.item===item).delta,mastery:delta};
  const model=modelChange({...holyProfile,holy:verifiedHoly,stats:{...holyProfile.stats,mastery:stat}},"healer",change);
  return {verification:"variant_verified",roleGain:{...change,metric:"intellect",model}};
};
const rejected=withEcho(159259,-36),approved=withEcho(251127,0);
assert.deepEqual(healingDecision(rejected.roleGain.model,-36),{baseline:"gain",echo:"party",eligible:false});
assert(!routeTarget(rejected));
assert(routeTarget(approved));
assert(routeTarget(withEcho(268218,5)));
for(const bad of [{},{...mastery,rating_normalized:0},{...mastery,rating_bonus:NaN},{...mastery,value:20}])
  assert(!routeTarget(withEcho(251127,0,bad)));
for(const change of [m=>delete m.echo,m=>m.echo.rating++,m=>m.echo.trials.pop(),m=>m.echo.trials[0]=null,
  m=>m.echo.trials[1].swap.periodic=0,m=>m.echo.trials[1].base.echo=.5,m=>m.trials[1].base.echo=.5,
  m=>m.echo.trials[0].swap.holyTalents=[],m=>m.percent++,m=>m.echo.trials[0].swap.overheal=-1]){
  const t=structuredClone(approved);
  change(t.roleGain.model);
  assert(!routeTarget(t));
}
for(const echo of [0,NaN,-.1,Infinity])assert(!healingTrial(257,{...stats,echo},true,verifiedHoly));
assert(!healingTrial(256,{...stats,echo:.2},true));
console.log("PASS Echo cadence, residual balance, rating bands, mastery-sensitive routes and corrupted saves");

const {itemProbe}=await import("../lib/wow/gearFarm/itemProbe.ts");
const {talentSpecThemes:themesForItems}=await import("../lib/talentSpecThemes.ts");
for(const theme of themesForItems){
  const probe=themesForItems.find(t=>t.slug===itemProbe(theme));
  assert.equal(probe.classId,theme.classId);
  if(theme.role==="healer") assert(["melee","ranged"].includes(probe.role));
  else assert.equal(probe.slug,theme.slug);
}
