import assert from "node:assert/strict";
import {snapshotLoadout} from "../lib/wow/snapshotLoadout.ts";
import {validateGearLoadout} from "../lib/wow/gearCompatibility.ts";
const ring={item:{id:281029},slot:{type:"FINGER_1"},inventory_type:{type:"FINGER"},item_class:{id:4},item_subclass:{id:0},unique_equipped:"Unique-Equipped"};
const base=snapshotLoadout(ring);
assert.throws(()=>validateGearLoadout([base,{...base,slotType:"FINGER_2"}],66),/unique/);
for(const patch of [{item_class:{id:2}},{unique_equipped:"Unique-Equipped: Family (1)"},{inventory_type:{type:"TRINKET"}}])assert.throws(()=>snapshotLoadout({...ring,...patch}));
console.log("PASS missing catalog record, instance proof and grouped restrictions");
