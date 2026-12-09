import assert from "node:assert/strict";
import {masteryMultiplier,masteryScenarios} from "../lib/wow/gearFarm/healingMastery.ts";
import {healingTrial} from "../lib/wow/gearFarm/healing.ts";

const shaman={spec:264,rating:914,bonus:59.608696,value:92.608696,health:644680};
const [[base,swap]]=masteryScenarios(shaman,-46,8004);
assert.equal(base.key,"deep");
assert(Math.abs(base.rate-swap.rate-.03)<1e-10);
const mult=(key,debt=50,hots=0,atonement=false)=>masteryMultiplier({key,health:100,rate:.4},debt,hots,atonement);
assert.equal(mult("firstHot",50,2),1.4);
assert.equal(mult("allHots",50,2),1.8);
assert.equal(mult("firstHot"),1);
assert.equal(mult("grace"),1);
assert.equal(mult("grace",50,0,true),1.4);
assert.equal(mult("deep"),1.2);
assert.equal(mult("deep",200),1.4);
assert.equal(mult("halfLife"),1);
assert.equal(mult("halfLife",51),1.4);
assert.equal(mult("fullLife",0),1);
assert.equal(mult("fullLife",1),1.4);
assert.equal(mult("halfLight"),1.2);
assert.equal(mult("fullLight"),1.4);
assert.equal(mult("gust"),1);
for(const patch of [{rating:914.5},{value:NaN},{bonus:0},{spec:105},{health:0},{value:50},{spec:"264"}])
  assert.equal(masteryScenarios({...shaman,...patch},-46),undefined);
for(const delta of [-915,NaN,1.5,9200])assert.equal(masteryScenarios(shaman,delta),undefined);
assert.equal(masteryScenarios(shaman,1,2061),undefined);
const disc={spec:256,rating:1133,bonus:33.251087,value:44.051083,health:567240};
assert.equal(masteryScenarios(disc,0),undefined);
assert.equal(masteryScenarios({...disc,grace:true},0)[0][0].key,"grace");
const stats={power:1,haste:1,crit:0,vers:0};
const monk=healingTrial(270,{...stats,mastery:{key:"gust",health:1000,rate:8}},true);
assert(Math.abs(monk.gust-(monk.casts[115151]+monk.casts[124682])*8.001)<1e-7);
assert.equal(healingTrial(270,{...stats,mastery:base},true),undefined);
const priest=healingTrial(256,{...stats,mastery:{key:"grace",health:1000,rate:.4}},false);
// The first shield lands before Atonement, then subsequent casts keep it up.
assert(Math.abs(priest.absorbed-4.638*(1+(priest.casts[17]-1)*1.4))<1e-6);
console.log("PASS six healer masteries, health thresholds, HoT limits, Gust procs and Atonement order");
