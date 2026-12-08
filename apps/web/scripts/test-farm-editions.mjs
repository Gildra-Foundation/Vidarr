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
