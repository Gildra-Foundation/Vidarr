import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {comparisonEngine,effectNotice,effectScope,pairRates,eyeRevision,regenScope,presetLoss} from "../lib/wow/gear/foreverEffects.ts";
import {foreverPickerCopy} from "../components/wow/forever/foreverPickerCopy.ts";

const raw=readFileSync(new URL("../data/wow/forever/picker-effects.json",import.meta.url));
const {engine,unverified}=JSON.parse(raw);
assert.equal(createHash("sha256").update(raw).digest("hex"),"be58bcfe47702e5e8e70bba2fa798424d236b7636cef6307d7ea37153a569313");
assert.equal(unverified.length,496);
const swap=(old,id)=>({oldItem:{id:old},item:{id}});
assert(!unverified.includes(14576));
assert(!unverified.includes(13353));
for(const id of [...unverified,14576,13353]){
  assert.equal(effectScope(engine,swap(13960,id)),"next");
  assert.equal(effectScope(engine,swap(id,13960)),"old");
  assert.equal(effectScope(engine,swap(id,9492)),"both");
  assert.equal(effectScope(engine,{item:{id,randomSuffix:1}}),"next");
  assert.equal(effectScope("another engine",swap(id,id)),undefined);
}
for(const id of [3456,5198,9492,11808,13353,13382,18354,273840,276743]){
  assert.equal(effectScope(engine,swap(13960,id),pairRates),"next");
  assert.equal(effectScope(engine,swap(id,13960),pairRates),"old");
  assert.equal(effectScope(engine,swap(id,id),pairRates),"both");
}
for(const id of [13408,14576]){
  assert.equal(effectScope(engine,swap(id,id),pairRates),undefined);
  assert.equal(effectScope(engine,swap(id,9492),pairRates),"next");
  assert.equal(effectScope(engine,swap(9492,id),pairRates),"old");
  assert.equal(effectScope(engine,swap(id,id),"unknown"),"both");
}
for(const id of [14576,13408,273840]){
  assert.equal(effectScope(engine,swap(id,id),eyeRevision),undefined);
  assert.equal(effectScope(engine,swap(id,13353),eyeRevision),"next");
  assert.equal(effectScope(engine,swap(13353,id),eyeRevision),"old");
}
assert.equal(effectScope(engine,swap(273840,273840),"unknown"),"both");
assert.notEqual(comparisonEngine(engine,eyeRevision),comparisonEngine(engine,pairRates));
assert.notEqual(comparisonEngine(engine,pairRates),comparisonEngine(engine));
assert.equal(comparisonEngine(engine),engine);
assert.equal(effectScope(engine,swap(14576,14576)),"both");
assert.equal(effectScope(engine,swap(9492,14576)),"both");
assert.equal(effectScope(undefined,swap(14576,13960)),undefined);
for(const change of [{},{oldItem:{}},swap(13960,3078),swap(1447,7717)]){
  assert.equal(effectScope(engine,change),undefined);
}
for(const lang of ["en","ru"]){
  const messages=foreverPickerCopy[lang];
  const copy=messages.effects;
  for(const id of [3456,9492,11808,13382]){
    for(const revision of [pairRates,eyeRevision]){
      for(const [scope,change] of [["old",swap(id,11729)],["next",swap(11729,id)],["both",swap(id,3456)]]){
        assert.deepEqual(effectNotice(engine,change,revision,messages),{scope,text:messages.missingUse[scope]});
        assert.match(messages.missingUse[scope],lang==="ru"?/использования/:/on-use/);
      }
      assert.equal(effectNotice(engine,swap(id,13353),revision,messages).text,copy.both);
      assert.equal(effectNotice(engine,swap(13353,id),revision,messages).text,copy.both);
    }
    assert.equal(effectNotice(engine,swap(11729,id),"unknown",messages).text,copy.next);
    assert.equal(effectNotice(undefined,swap(id,11729),eyeRevision,messages),undefined);
  }
  assert.equal(effectNotice(engine,swap(11729,273840),eyeRevision,messages),undefined);
  assert.equal(new Set(Object.values(copy)).size,4);
  assert.equal(copy.saved,lang==="ru"?"Эффект не проверен":"Unverified effect");
  for(const key of ["next","old","both"])assert(copy[key].includes("DPS"));
}
console.log("PASS 496 effects plus partial Corruption and Book of the Dead, old/new/both, empty slots, build isolation and localized copy");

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

const primary={gain:0.993,gainStandardError:0.158};
const secondary={gain:-5.131,standardError:0.231};
assert(presetLoss(primary,secondary));
assert(presetLoss({gain:1,gainStandardError:0},{gain:-1,standardError:0}));
for(const patch of [{gain:0},{gain:-2},{gain:1.96,gainStandardError:1},{gainStandardError:-1},{gain:Infinity}]){
  assert(!presetLoss({...primary,...patch},secondary));
}
for(const patch of [{gain:1},{gain:0},{gain:-1.96,standardError:1},{standardError:-1},{gain:NaN},{standardError:Infinity}]){
  assert(!presetLoss(primary,{...secondary,...patch}));
}
for(const lang of ["en","ru"]){
  const copy=foreverPickerCopy[lang];
  assert(copy.presetLoss.includes("ForeverSims")&&copy.presetLoss.includes("DPS"));
  assert.notEqual(copy.presetLoss,copy.presetCheck);
}
console.log("PASS opposite preset direction, confidence boundaries, invalid inputs and RU/EN");
const raidEngine="b493565a7fd2627997bb742643b360eb11ef4d6d";
assert.equal(effectScope(raidEngine,swap(278304,278501)),undefined);
assert.equal(effectScope(raidEngine,swap(17067,13382)),undefined);
assert.equal(regenScope(raidEngine,swap(278250,278476)),"both");
const hotfixEngine="46289988c07ec4f7b09694f5c16fa6eea0ba82f7";
assert.equal(regenScope(hotfixEngine,swap(278250,278476)),"both");
assert.equal(regenScope(hotfixEngine,swap(6461,278239)),undefined);
assert.equal(effectScope(hotfixEngine,swap(934,937)),"both");
const tips=JSON.parse(readFileSync(new URL("../data/wow/forever/raid-tooltips.json",import.meta.url)));
assert.equal(Object.keys(tips).length,52);
for(const lang of ["en","ru"]){
  for(const tip of Object.values(tips))assert(tip[lang].trim());
  for(const msg of Object.values(foreverPickerCopy[lang].missingSummons))assert(msg.includes("DPS"));
}
console.log("PASS raid tooltip languages and summon limits");
