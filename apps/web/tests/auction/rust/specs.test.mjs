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

test("Character restrictions include signed DB2 masks, rank and the upper race word",async()=>{
  const {normalizeGearCandidate} = await import("../../../lib/wow/gearCandidates.ts");
  const ctx={classId:1,specId:72,slotType:"CHEST",characterLevel:90,raceId:65,faction:"HORDE",currentItemLevel:200,
    professions:{ranks:{123:null,456:6},complete:true},acquisition:{type:"auction",evidence:"auction"},
    season:{id:"s",patch:"p",expansionId:11,activityNames:[]}};
  const check=(fields,extra={})=>normalizeGearCandidate({id:"id",externalId:12,name:"armor",
    payload:{db2:{ExpansionID:11,BaseItemLevel:100,...fields}},
    tooltip:{blocks:[{type:"item_registry",class_id:4,subclass_id:4,inventory_type:5},
      {type:"item_variants",entries:[{key:"base",item_level:300,bonus_list_ids:[],context_id:0}]}]}},
    {...ctx,...extra}).rejectionReasons;
  assert.deepEqual(check({AllowableClass:"-1",AllowableRaces_1:1,Flags_1:1,RequiredSkill:123,RequiredSkillRank:0}),[]);
  assert.deepEqual(check({AllowableClass:"18446744073709551616",AllowableRaces_0:1,Flags_1:2,RequiredSkill:456,RequiredSkillRank:7,RequiredLevel:91}),
    ["class_restricted","race_restricted","profession_restricted","faction_restricted","level_restricted"]);
  assert.deepEqual(check({AllowableClass:"+1",RequiredSkill:123,RequiredSkillRank:1}),["class_restricted","equip_requirements_unverified"]);
  assert.deepEqual(check({AllowableRaces_1:"9223372036854775808",RequiredSkill:456,RequiredSkillRank:6},{raceId:128}),[]);
});
