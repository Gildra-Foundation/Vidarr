import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {foreverSlot,foreverSlots,foreverWireSlots,parseSlots,retailSlots} from "../lib/wow/gear/slots.ts";
const rules=JSON.parse(readFileSync(new URL("../../../scripts/forever-auction/equipment-rules.json",import.meta.url)));
assert.equal(retailSlots.length,16);
assert.equal(foreverSlots.length,17);
for(const [i,name] of foreverWireSlots.entries()) {
  assert.equal(rules.slots["ItemSlot"+name],i);
  assert.equal(foreverSlot(name),foreverSlot(i));
  assert.equal(foreverSlot(name),foreverSlots[i]);
}
for(const bad of ["17",17,-1,1.2,null,"RANGED"])assert.throws(()=>foreverSlot(bad));
for(const bad of [[],["HEAD","HEAD"],["RANGED"],["Head"]])assert.throws(()=>parseSlots("retail",bad));
assert.deepEqual(parseSlots("forever",["RANGED","HEAD"]),["HEAD","RANGED"]);
console.log("PASS retail and Forever slot identity and native ordering");
import {checkBudget,checkScope,confirmedGain,checkForeverResult,noPurchaseAdvantage} from "../lib/wow/gear/recommendation.ts";
for (const edition of ["retail","forever"]) {
  checkScope(edition,["MAIN_HAND","FINGER_2"],["FINGER_2"]);
  assert.throws(()=>checkScope(edition,["MAIN_HAND"],["OFF_HAND"]),/slot_locked/);
  checkBudget(500,500);
  for(const n of [501,Infinity,-1,NaN,0.2])assert.throws(()=>checkBudget(n,500));
  for(const n of [1,0,-1,Infinity,NaN])assert.equal(confirmedGain(n,1),false);
  assert.equal(confirmedGain(1.1,1),true);
}
const row={gain:2,gainStandardError:1,dps:1500,copper:100,purchases:[{id:1,copper:100}],changes:[{slot:"Ranged"}]};
{
  const free={copper:0,dps:526.634145}, paid={copper:2100,dps:524.617208};
  assert.ok(Math.abs(noPurchaseAdvantage(free,paid)-2.016937)<1e-8);
  assert.equal(noPurchaseAdvantage(free,{...paid,dps:free.dps}),0);
  assert.equal(noPurchaseAdvantage({...free,copper:1},paid),null);
  assert.equal(noPurchaseAdvantage(free,{...paid,dps:527}),null);
  assert.equal(noPurchaseAdvantage(free,free),null);
  assert.equal(noPurchaseAdvantage(null,paid),null);
  assert.equal(noPurchaseAdvantage(free,null),null);
  assert.equal(noPurchaseAdvantage({...free,dps:Infinity},paid),null);
  assert.equal(noPurchaseAdvantage(free,{...paid,dps:NaN}),null);
}
assert.ok(checkForeverResult(row,[16],100));
assert.equal(checkForeverResult({...row,gain:1.9},[16],100),false);
assert.throws(()=>checkForeverResult(row,[15],100));
assert.throws(()=>checkForeverResult({...row,copper:0},[16],100));
import {gearOwner,foreverOwner} from "../lib/wow/gear/owner.ts";
const user=gearOwner({battleNetAccessToken:"t",farmAccount:"one"});
assert.equal(user,gearOwner({battleNetAccessToken:"new",farmAccount:"one"}));
assert.notEqual(user,gearOwner({battleNetAccessToken:"t",farmAccount:"two"}));
assert.notEqual(user,foreverOwner(user,""));
assert.equal(foreverOwner(user,"guest1"),foreverOwner(user,"guest2"));
assert.notEqual(foreverOwner(user,""),foreverOwner(undefined,user));
assert.notEqual(foreverOwner(undefined,"1"),foreverOwner(undefined,"2"));
