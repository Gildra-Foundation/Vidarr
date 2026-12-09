import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {effectScope,regenScope} from "../lib/wow/gear/foreverEffects.ts";
import {foreverPickerCopy} from "../components/wow/forever/foreverPickerCopy.ts";

const raw=readFileSync(new URL("../data/wow/forever/picker-effects.json",import.meta.url));
const {engine,unverified}=JSON.parse(raw);
assert.equal(createHash("sha256").update(raw).digest("hex"),"be58bcfe47702e5e8e70bba2fa798424d236b7636cef6307d7ea37153a569313");
assert.equal(unverified.length,496);
const swap=(old,id)=>({oldItem:{id:old},item:{id}});
assert(!unverified.includes(14576));
for(const id of [...unverified,14576]){
  assert.equal(effectScope(engine,swap(13960,id)),"next");
  assert.equal(effectScope(engine,swap(id,13960)),"old");
  assert.equal(effectScope(engine,swap(id,9492)),"both");
  assert.equal(effectScope(engine,{item:{id,randomSuffix:1}}),"next");
  assert.equal(effectScope("another engine",swap(id,id)),undefined);
}
assert.equal(effectScope(engine,swap(14576,14576)),"both");
assert.equal(effectScope(engine,swap(9492,14576)),"both");
assert.equal(effectScope(undefined,swap(14576,13960)),undefined);
for(const change of [{},{oldItem:{}},swap(13960,3078),swap(1447,7717)]){
  assert.equal(effectScope(engine,change),undefined);
}
for(const lang of ["en","ru"]){
  const copy=foreverPickerCopy[lang].effects;
  assert.equal(new Set(Object.values(copy)).size,4);
  assert.equal(copy.saved,lang==="ru"?"Эффект не проверен":"Unverified effect");
  for(const key of ["next","old","both"])assert(copy[key].includes("DPS"));
}
console.log("PASS 496 effects plus partial Corruption, old/new/both, empty slots, build isolation and localized copy");

const regen=readFileSync(new URL("../data/wow/forever/picker-regen.json",import.meta.url));
assert.equal(createHash("sha256").update(regen).digest("hex"),"3fbe6a85b60bddef58907874c4c6e245a01332537cba67961929d04e7e4ad699");
const {hp5,catalog,engine:build}=JSON.parse(regen);
assert.equal(build,engine);
assert.equal(catalog,JSON.parse(raw).catalog);
assert.equal(Object.keys(hp5).length,70);
for(const id of Object.keys(hp5).map(Number)){
  assert(Number.isInteger(hp5[id])&&hp5[id]>0);
  assert.equal(regenScope(engine,swap(13960,id)),"next");
  assert.equal(regenScope(engine,swap(id,13960)),"old");
  assert.equal(regenScope(engine,swap(id,6461)),"both");
  assert.equal(regenScope(engine,{item:{id,randomSuffix:1}}),"next");
  assert.equal(regenScope("another engine",swap(id,id)),undefined);
  assert.equal(regenScope(engine,swap(String(id),true)),undefined);
}
for(const change of [{},{oldItem:{}},swap(13960,3078),{item:{id:13960,hp5:10}}]){
  assert.equal(regenScope(engine,change),undefined);
}
assert.match(foreverPickerCopy.ru.regen,/восстановление здоровья/);
assert.match(foreverPickerCopy.en.regen,/health regeneration/);
console.log("PASS 70 health regeneration caveats");
