import {test} from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {equipmentCompatibility,auctionSummarySlotMatch} from "../../../lib/wow/gearCompatibility.ts";

test("Retail class, inventory, hand and proficiency matrix from the original server",()=>{
  const specs=[[71,72,73],[65,66,70],[253,254,255],[259,260,261],[256,257,258],[250,251,252],
    [262,263,264],[62,63,64],[265,266,267],[268,269,270],[102,103,104,105],[577,581,1480],[1467,1468,1473]];
  const slots=["HEAD","NECK","SHOULDER","CHEST","WAIST","LEGS","FEET","WRIST","HANDS","FINGER_1",
    "FINGER_2","TRINKET_1","TRINKET_2","BACK","MAIN_HAND","OFF_HAND","UNKNOWN"];
  const h=createHash("sha256");
  for (const slotType of slots) for (let inventoryType=-1;inventoryType<=28;inventoryType++){
    const compatible=auctionSummarySlotMatch(inventoryType,[slotType]);
    h.update(String(compatible));
    for (const [i,row] of specs.entries()) for (const specId of [...row,0]) {
      for (const itemClassId of [2,4,0]) for(let itemSubclassId=-1;itemSubclassId<=(compatible ? 20 : 0);itemSubclassId++){
        h.update(String(equipmentCompatibility({classId:i+1,specId,slotType,itemClassId,itemSubclassId,inventoryType}))+"|");
      }
    }
  }
  assert.equal(h.digest("hex"),"ae1c31a6c8d6d1ada834f21d2451ab3b3daf3afeeccd572bbed57be5c4d68390");
});
