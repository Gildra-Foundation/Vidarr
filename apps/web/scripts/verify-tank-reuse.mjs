import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";
import {join} from "node:path";
import {prepareGearLoadout} from "../lib/wow/gearSimulation.ts";

// Reconstruct both encounters from the independent all-slot input. Compare
// equipped items in memory only. Only changes to public drops are hashed.
export function repeatedDrops(folder) {
  const {options,armory,loadout}=JSON.parse(readFileSync(join(folder,"all581-input.json")));
  assert.equal(armory.activeSpecializationId,581);
  return compareInputs(options,armory,loadout,[271535,271540]);
}

export function compareInputs(options,armory,loadout,items) {
  return items.map(item=>{
    const drops=options.filter(o=>o.target.itemId===item);
    assert.equal(drops.length,2);
    const prepared=drops.map(o=>prepareGearLoadout({selections:[o],equipment:armory.equipment,
      loadout,specId:armory.activeSpecializationId}));
    assert.deepEqual(prepared[0].removedSlots,[]);
    assert.deepEqual(prepared[1].removedSlots,[]);
    assert(JSON.stringify(prepared[0].equipment)===JSON.stringify(prepared[1].equipment),"Different equipped items");
    assert.equal(JSON.stringify(prepared[0].changes),JSON.stringify(prepared[1].changes));
    const sources=drops.map(o=>[o.activityId,o.target.encounterId,o.target.tokenId]).sort();
    assert.notEqual(sources[0][1],sources[1][1]);
    return {item,sources,digest:digest(prepared[0].changes),equipment:prepared[0].equipment};
  });
}
export function digest(changes) {
  return createHash("sha256").update(JSON.stringify(changes)).digest("hex");
}
