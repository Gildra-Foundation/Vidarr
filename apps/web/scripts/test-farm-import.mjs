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

import {exportMinute,requireVaultWeek} from "../lib/wow/gearFarm/vaultExport.ts";
const stamp=(wall,zone="Europe/Warsaw",header="Alpha - Fire")=>
  exportMinute("# "+header+" - "+wall+" - EU/Test Realm\r\n"+raw,data,zone);
const reset=Date.parse("2026-12-09T04:00:00Z");
const period={startAt:reset,resetAt:new Date(reset+604800000).toISOString()};
const importTime=reset+90000;
for(const [wall,zone] of [["2026-12-09 05:00","Europe/Warsaw"],["2026-12-08 20:00","America/Los_Angeles"],
  ["2026-12-09 09:45","Asia/Kathmandu"],["2026-12-09 17:00","Pacific/Auckland"],["2026-12-09 04:00","UTC"]]){
  const exportedAt=stamp(wall,zone);
  assert.equal(exportedAt,reset);
  assert.doesNotThrow(()=>requireVaultWeek({exportedAt,importedAt:importTime},period,importTime));
}
assert.equal(stamp("2026-12-09 05:00","Europe/Warsaw","Alpha"),reset);
assert.equal(stamp("2026-12-09 04:59"),reset-60000);
for(const [wall,zone] of [["2026-02-31 12:00","Europe/Warsaw"],["2026-12-08 25:00","Europe/Warsaw"],
  ["2026-03-29 02:30","Europe/Warsaw"],["2026-10-25 02:30","Europe/Warsaw"],["2026-12-09 04:00","Invalid/Zone"]])
  assert.equal(stamp(wall,zone),undefined);
assert.equal(stamp("2026-12-09 05:00","Europe/Warsaw","Beta - Fire"),undefined);
assert.equal(exportMinute(raw,data,"UTC"),undefined);
assert.equal(exportMinute("# Alpha - 2026-12-09 05:00 - US/Test Realm",data,"UTC"),undefined);
for(const exportedAt of [undefined,reset-60000,importTime+60000,Infinity,NaN]){
  assert.throws(()=>requireVaultWeek({exportedAt,importedAt:importTime},period,importTime),/vault_week_unverified/);
}
const current={exportedAt:reset,importedAt:importTime};
for(const invalid of [undefined,{}, {startAt:reset}, {...period,resetAt:"invalid"}])
  assert.throws(()=>requireVaultWeek(current,invalid,importTime),/vault_week_unverified/);
for(const now of [importTime-1,reset+604800000])
  assert.throws(()=>requireVaultWeek(current,period,now),/vault_week_unverified/);
assert.throws(()=>requireVaultWeek({exportedAt:reset},period,importTime),/vault_week_unverified/);
console.log("PASS Vault export time across five zones, weekly reset, DST gaps and repeated minutes, stale and future imports");

const balances=tail=>parseSimcExport(raw.slice(0,raw.indexOf("# catalyst_currencies="))+tail,"retail");
assert.deepEqual(balances("# upgrade_currencies=\n# catalyst_currencies=").currencies,{});
assert.deepEqual(balances("# upgrade_currencies=i:3445:120/c:3445:20\n# catalyst_currencies=3465:0").currencies,
  {3445:20,3465:0});
for(const invalid of ["# upgrade_currencies=c:3445:2/c:3445:60","# upgrade_currencies=c:3445:1=c:3446:50",
  "# upgrade_currencies=c:3465:3","# catalyst_currencies=3445:60","# catalyst_currencies=3465:0/3465:4",
  "# upgrade_currencies=c:3445:40\n# upgrade_currencies=c:3446:20","# slot_high_watermarks=2:321:324",
  "# upgrade_currencies=c:3443:5/","# upgrade_currencies=c:3445:-1"])
  assert.throws(()=>balances(invalid),/invalid_currency|repeated_section/);
console.log("PASS empty resource sections, item namespaces, invalid currencies and conflicting SimC records");
import {replaceImportedBudget,upgradeSteps} from "../lib/wow/gearFarm/resources.ts";
const old={selectedSlots:["HEAD"],hero:80,myth:20,charges:4,budgetGold:500,importId:"old"};
const fresh=replaceImportedBudget(old,{importId:"next",resources:importedResources(balances("# upgrade_currencies=c:3443:20").currencies)});
assert.deepEqual(fresh,{selectedSlots:["HEAD"],veteran:20,budgetGold:500,importId:"next"});
assert.equal(old.hero,80);
assert.deepEqual(replaceImportedBudget(fresh),{selectedSlots:["HEAD"],budgetGold:500});
assert.deepEqual(replaceImportedBudget(old,{importId:"empty",resources:{}}),{selectedSlots:["HEAD"],budgetGold:500,importId:"empty"});
assert.deepEqual(upgradeSteps({bonuses:{1:{upgrade:{group:617,level:1,seasonId:37}}}},1,fresh),[]);
console.log("PASS sparse and empty imports remove unaffordable ranks without changing slots or gold");
import {inventoryRanks} from "../lib/wow/gearFarm/inventoryRanks.ts";
const track=[4,5,6].map((level,i)=>({level,bonusId:12844+i,group:617,itemLevel:315+i*3,seasonId:37,currency:{id:3445,amount:20}}));
const source={items:new Map([[159337,{inventoryType:10}]]),tracks:{617:track},bonuses:{
  3:{id:3},4:{id:4},5:{id:5,dropLevelCurve:{}},6:{id:6,itemLevel:{amount:92,squishEra:1}},
  ...Object.fromEntries(track.map(upgrade=>[upgrade.bonusId,{upgrade,itemLevel:{amount:upgrade.itemLevel,squishEra:2}}]))
}};
const gloves={id:159337,bonusIds:[3,12844,4],dropLevel:90,enchantId:9,gemIds:[10]};
const choices=(hero,character,changes={},table=source)=>inventoryRanks(table,{...gloves,...changes},"HANDS",{hero},{8:{character,account:321}});
for(const [hero,mark,costs] of [[19,0,[]],[20,0,[20]],[39,0,[20]],[40,0,[20,40]],[0,318,[0]],[20,318,[0,20]],[0,321,[0,0]]]){
  const steps=choices(hero,mark);
  assert.deepEqual(steps.map(s=>s.upgrade.cost),costs);
  assert.deepEqual(steps.map(s=>s.bonusIds),costs.map((_,i)=>[3,12845+i,4]));
}
assert.deepEqual(gloves.bonusIds,[3,12844,4]);
for(const changes of [{id:1},{bonusIds:[12844,12844]},{bonusIds:[12844,12845]},{bonusIds:[5,12844]},
  {bonusIds:[6,12844]},{bonusIds:[12844,999]},{bonusIds:[3]},{bonusIds:[12846]},{craftedStats:[1,2]},
  {craftingQuality:5},{redirectedBaseStats:1}])assert.deepEqual(choices(40,321,changes),[]);
for(const change of [{seasonId:36},{bonusId:12845},{itemLevel:318},{group:618},{level:2}]){
  const altered=structuredClone(source);
  Object.assign(altered.bonuses[12844].upgrade,change);
  assert.deepEqual(choices(40,321,{},altered),[]);
}
const ranked=choices(40,0).map(({upgrade})=>({copy:0,target:{upgrade}}));
assert.throws(()=>farmSetCost(ranked,{hero:60}),/inventory_copy_reused/);
assert.throws(()=>farmSetCost([ranked[0],{...ranked[1],copy:1}],{hero:59}),/resource_budget/);
assert.equal(farmSetCost([ranked[0],{...ranked[1],copy:1}],{hero:60}),0);
console.log("PASS inventory ranks preserve other bonuses, enforce character thresholds, single copies and joint cost");
