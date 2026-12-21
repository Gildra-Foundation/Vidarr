import assert from "node:assert/strict";
import {conflictingConditions} from "../lib/wow/gear/combatPolicy.ts";

for(const kind of ["rage","seconds","remaining","targets","health","stacks"]){
  const lo={kind,op:"gte",value:2};
  const hi={kind,op:"lte",value:1};
  assert.ok(conflictingConditions([lo,hi]));
  assert.ok(conflictingConditions([hi,{kind:"phase",value:"normal"},lo]));
  assert.equal(conflictingConditions([lo,{...hi,value:2}]),false);
  assert.equal(conflictingConditions([lo,{...hi,op:"gte"}]),false);
  assert.equal(conflictingConditions([lo,{...hi,kind:kind==="rage"?"targets":"rage"}]),false);
}
const buff={kind:"buff",aura:"enrage",active:true};
const absent={...buff,active:false};
assert.ok(conflictingConditions([buff,absent]));
assert.equal(conflictingConditions([buff,{...absent,aura:"avatar"}]),false);
const phase={kind:"phase",value:"execute"};
assert.ok(conflictingConditions([phase,{kind:"phase",value:"normal"}]));
assert.equal(conflictingConditions([phase,phase,buff,buff]),false);
assert.equal(conflictingConditions([]),false);
console.log("Conjunctions, reversed bounds, inclusive equality, distinct auras and phases OK");
