import assert from "node:assert/strict";
import {parseSimcExport,assertInventoryProfile,inventoryModifiers} from "../lib/wow/gear/simcImport.ts";
const raw=`# SimC Addon 12.1.0
# WoW 12.1.0.71000, TOC 120100
mage="Alpha"
level=90
region=eu
server=Test_Realm
### Offspec Loadouts: Frost
head=,id=15
finger1=,id=20
### Gear from Bags
# finger1=,id=10,enchant_id=88,bonus_id=2/3,gem_id=44/45
# finger1=,id=10,bonus_id=2/3
# head=,id=51,unmodeled=9
### Weekly Reward Choices
# neck=,id=99,bonus_id=70
### Other
# wrist=,id=33
# slot_high_watermarks=9:248:252/10:250:250
# catalyst_currencies=3378:5/3465:2
# upgrade_currencies=c:3443:25/c:3444:40`;
const data=parseSimcExport(raw,"retail");
assert.equal(parseSimcExport(raw+'\nsource="armory"',"retail").name,"Alpha");
assert.throws(()=>parseSimcExport(raw.replace("mage=","source="),"retail"));
assert.throws(()=>parseSimcExport(raw+'\npriest="Beta"',"retail"));
assert.equal(data.bags.length,2);
assert.equal(data.skipped,1);
assert.deepEqual(data.bags[0],{id:10,slot:"FINGER_1",enchantId:88,bonusIds:[2,3],gemIds:[44,45]});
assert.equal(data.vault[0].id,99);
assert.equal(data.marks[9].character,248);
assert.equal(data.currencies[3444],40);
const c={name:"alpha",region:"eu",level:90,realm:{name:"Test Realm",slug:"test-realm"}};
const g=[{itemId:15,slotType:"HEAD"},{itemId:20,slotType:"FINGER_1"}];
assertInventoryProfile(data,c,g);
for(const diff of [{name:"other"},{region:"us"},{level:89}])assert.throws(()=>assertInventoryProfile(data,{...c,...diff},g));
assert.throws(()=>assertInventoryProfile(data,c,g.slice(1)));
assert.throws(()=>parseSimcExport(raw,"forever"));
assert.throws(()=>parseSimcExport(raw+"\n### Gear from Bags","retail"));
console.log("PASS SimC inventory preserves copies and separates weekly choices, edition and character");
import {inventoryStore} from "../lib/wow/gearFarm/inventoryStore.ts";
import {mkdtempSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {randomUUID} from "node:crypto";
const dir=mkdtempSync(tmpdir()+"/inventory-");
process.env.GILDRA_AUCTION_STATE_DIR=dir;
process.env.AUTH_SECRET=randomUUID();
try {
  const store=inventoryStore("alice","char");
  const {importId}=store.save(raw);
  const {importedAt,...saved}=store.read(importId);
  assert.ok(importedAt);assert.deepEqual(saved,data);
  assert.throws(()=>inventoryStore("bob","char").read(importId));
  assert.throws(()=>inventoryStore("alice","other").read(importId));
  store.clear();
  assert.throws(()=>store.read(importId));
} finally {rmSync(dir,{recursive:true,force:true});}
import {farmSetCost} from "../lib/wow/gearFarm/loadouts.ts";
const owned={copy:0,target:{}};
assert.throws(()=>farmSetCost([owned,owned],{}),/inventory_copy_reused/);
assert.equal(farmSetCost([owned,{...owned,copy:1}],{}),0);
assert.throws(()=>farmSetCost([owned,{...owned,copy:1}],{vault:true}),/multiple_vault_choices/);
import {importedResources} from "../lib/wow/gearFarm/resources.ts";
import {vaultWeek} from "../lib/wow/gearFarm/weekly.ts";
assert.deepEqual(importedResources(data.currencies),{veteran:25,champion:40,charges:2});
assert.deepEqual(importedResources({3378:3}),{});
assert.equal(vaultWeek({start_timestamp:0,end_timestamp:604799000},500).startAt,0);
assert.throws(()=>vaultWeek({start_timestamp:0,end_timestamp:604799000},604800000));
const extra="content_tuning=3321,drop_level=90,crafted_stats=49/36,redirected_base_stats=28,crafting_quality=5";
const modified=tail=>parseSimcExport(raw.replace("id=10,bonus_id=2/3","id=10,bonus_id=2/3,"+tail)
  .replace("id=99,bonus_id=70","id=99,bonus_id=70,"+tail),"retail");
for(const row of [modified(extra).bags[1],modified(extra).vault[0]]){
  assert.deepEqual(inventoryModifiers(row),[{type:9,value:90},{type:28,value:3321},
    {type:29,value:49},{type:30,value:36},{type:64,value:28}]);
  assert.equal(row.craftingQuality,5);
}
for(const bad of ["crafted_stats=1","crafted_stats=40/40","crafted_stats=36/49/40","crafting_quality=6",
  "crafting_quality=0","content_tuning=10000001","content_tuning=0","redirected_base_stats=0",
  "crafted_stats=40,crafted_stats=36","drop_level=91","gem_bonus_id=1/2","unknown=13"]){
  const parsed=modified(bad);
  assert.equal(parsed.skipped,3,bad);
  assert.equal(parsed.bags.length,1);
  assert.equal(parsed.vault.length,0);
}
assert.equal(parseSimcExport(raw.replace("id=99,bonus_id=70","id=99,crafting_quality=4"),"retail").vault.length,0);
assert.equal(parseSimcExport(raw.replace("id=99,","id=99oops,"),"retail").vault.length,0);
