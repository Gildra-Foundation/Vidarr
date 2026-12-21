import assert from "node:assert/strict";
import {replayUncertainty} from "../lib/wow/gear/replayUncertainty.ts";

const row=(delta,stats)=>({dps:[500,500+delta],delta,...stats});
for(const sign of [-1,1]){
  const paired=replayUncertainty(row(sign*1.96,{se:1}));
  assert.deepEqual(paired,{paired:true,margin:1.96,uncertain:true});
  assert.equal(replayUncertainty(row(sign*1.961,{se:1})).uncertain,false);
  // 8 exceeds the independent margin for 3 and 2, but not the bound for unknown covariance.
  assert.deepEqual(replayUncertainty(row(sign*8,{errors:[3,2]})),{paired:false,margin:9.8,uncertain:true});
  assert.equal(replayUncertainty(row(sign*10,{errors:[2,3]})).uncertain,false);
}
assert.equal(replayUncertainty(row(0,{se:0})).uncertain,true);
assert.equal(replayUncertainty(row(13.71064759994178,{se:0.5280656890986112})).uncertain,false);
for(const invalid of [{},{se:-1},{se:NaN},{se:null},{errors:[-1,2]},{errors:[1]},{errors:[1,Infinity]}])
  assert.equal(replayUncertainty(row(2,invalid)),undefined);
assert.equal(replayUncertainty(row(NaN,{se:1})),undefined);
console.log("Paired and unknown-covariance replay bounds OK");

// Retained SimC combined-search measurements, 750 fights per loadout.
for(const [sample,expected] of [
  [{dps:[4607.766268598774,4504.570011094188],errors:[22.413960145367756,22.513848346213607],delta:-103.19625750458636},false],
  [{dps:[27902.77396488131,27958.629538733367],errors:[51.891344823798114,55.0474023560494],delta:55.855573852055386},true],
]){
  const estimate=replayUncertainty(sample);
  assert.equal(estimate.uncertain,expected);
  console.log("SimC",sample.delta.toFixed(2),estimate.margin.toFixed(2),estimate.uncertain);
}
