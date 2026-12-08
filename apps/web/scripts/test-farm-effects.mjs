import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {effectScope} from "../lib/wow/gear/foreverEffects.ts";
import {foreverPickerCopy} from "../components/wow/forever/foreverPickerCopy.ts";

const raw=readFileSync(new URL("../data/wow/forever/picker-effects.json",import.meta.url));
const {engine,unverified}=JSON.parse(raw);
assert.equal(createHash("sha256").update(raw).digest("hex"),"be58bcfe47702e5e8e70bba2fa798424d236b7636cef6307d7ea37153a569313");
assert.equal(unverified.length,496);
const swap=(old,id)=>({oldItem:{id:old},item:{id}});
for(const id of unverified){
  assert.equal(effectScope(engine,swap(13960,id)),"next");
  assert.equal(effectScope(engine,swap(id,13960)),"old");
  assert.equal(effectScope(engine,swap(id,9492)),"both");
  assert.equal(effectScope(engine,{item:{id,randomSuffix:1}}),"next");
  assert.equal(effectScope("another engine",swap(id,id)),undefined);
}
for(const change of [{},{oldItem:{}},swap(13960,3078),swap(1447,7717)]){
  assert.equal(effectScope(engine,change),undefined);
}
for(const lang of ["en","ru"]){
  const copy=foreverPickerCopy[lang].effects;
  assert.equal(new Set(Object.values(copy)).size,4);
  assert.equal(copy.saved,lang==="ru"?"Эффект не проверен":"Unverified effect");
  for(const key of ["next","old","both"])assert(copy[key].includes("DPS"));
}
console.log("PASS 496 effects, old/new/both, empty slots, build isolation and localized copy");
