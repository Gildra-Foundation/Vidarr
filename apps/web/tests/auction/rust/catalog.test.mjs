import {test} from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {auctionEnhancementCatalogInfo as info,auctionEnhancementRecords as rows,resolveExactEnhancements,
  armorEnchantGroup,directRatingHint} from "../../../lib/wow/auctionEnhancementCatalog.ts";

// Reference generated with f7231c8fc and the pinned catalog. Cover stock-independent
// restrictions separately from pricing and verify stable gap/choice ordering.
test("Native item masks, level ranges, profession gaps and direct rating hints",()=>{
  const digest=createHash("sha256");
  const add=entry=>digest.update(JSON.stringify(entry)??"missing");
  for (const r of rows) add([r.key,directRatingHint(r.kind,r.simulationId)]);
  const professions=[undefined,[],{complete:false,ranks:{202:null,333:10}},
    {complete:true,ranks:Object.fromEntries(rows.filter(r=>r.profession).map(r=>[r.profession.id,r.profession.rank]))}];
  for(let n=0;n<640;n++) {
    const target={itemId:100,build:info.build,revision:info.simcRevision,engine:"SimulationCraft fixture",
      inventoryType:n%32,itemClassId:n%2 ? 4 : 2,itemSubclassId:(n*17+Math.floor(n/32))%32,
      itemLevel:[1,80,89,90,120,150,500][n%7],socketColors:[n%4===0 ? 0 : 14,0,0],
      hasOnUseEffect:[undefined,true,false][n%3]};
    add(armorEnchantGroup(target));
    for (const facts of professions) {
      const row=resolveExactEnhancements(target,{level:n%4 ? 90 : 30,faction:[undefined,"ALLIANCE","HORDE"][n%3],professions:facts});
      assert.ok(row.verified);
      add([row.enchantApplicable,row.coverageGaps,row.enchantChoices.map(e=>e.key),row.gemChoices["0"]?.map(e=>e.key)]);
    }
  }
  assert.equal(digest.digest("hex"),"957e196578505f9dfbb4254431ee640ae1d5f73438d52367b5babe945b319a77");
});
