import assert from "node:assert/strict";
import {activation,isUseItem,activationParameters} from "../lib/wow/gear/foreverUse.ts";
for(const id of [3456,9492,11808,13382]){
  assert(isUseItem(id));
  const {initial,max}=activationParameters(id);
  for(const raw of ["","-1","1.5","2e2"," ","NaN","Infinity",String(max+1)])assert.equal(activation(id,raw),undefined);
  assert(activation(id,String(initial)));
  assert(activation(id,"0"));
}
for(const id of [undefined,13353,0,"3456",null])assert(!isUseItem(id));
for(let t=0;t<=10;t++)assert.deepEqual(activation(11808,String(t)),{kind:"transfer",min:59*t,max:99*t});
for(const t of [0,1,120,180,181,300])assert.equal(activation(3456,String(t)).seconds,Math.min(t,180));
assert.deepEqual(activation(9492,"3"),{kind:"lightning",min:567,max:627,shield:5});
assert.deepEqual(activation(13382,"2"),{kind:"cannon",min:170,max:278,undeadMin:340,undeadMax:556});
console.log("PASS four conditional use models, interrupted ticks, guardian lifetime, hit ranges, undead and invalid inputs");

const {foreverUseCopy}=await import("../components/wow/forever/foreverUseCopy.ts");
for(const lang of ["en","ru"]){
  const copy=foreverUseCopy[lang];
  for(const [item,count,expected] of [[3456,"230","180"],[9492,"2","378–418"],[11808,"3","177–297"],[13382,"4","680–1112"]]){
    const {max}=activationParameters(item);
    assert(copy.describe(activation(item,count),max).includes(expected));
    assert(copy.describe(activation(item,"-1"),max).includes(String(max)));
    assert(copy.label[item]);
    assert.notEqual(copy.equipped,copy.next);
  }
}
console.log("PASS localized per-use outputs, invalid counts and equipped vs new labels");
