import assert from "node:assert/strict";
import {readFileSync,mkdtempSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {randomUUID} from "node:crypto";
import {parseSimcExport} from "../lib/wow/gear/simcImport.ts";
import {inventoryStore} from "../lib/wow/gearFarm/inventoryStore.ts";

const {cases}=JSON.parse(readFileSync(new URL("../../../scripts/fixtures/retail-npc-quotes.json",import.meta.url)));
const price=cases[1].comment;
const date=ms=>new Date(ms).toISOString().slice(0,16).replace("T"," ");
const item="hands=,id=159337,bonus_id=12844,drop_level=90";
const sample=(quote=price,time=Date.now())=>[
  "# Alpha - Balance - "+date(time)+" - EU/Test","# SimC Addon 12.1.7-01","# WoW 12.1.7.71319, TOC 120107",
  'druid="Alpha"',"level=90","region=eu","server=test",price,item,"# ||cnIQ4:debug","",
  "### Gear from Bags",quote,"# "+item,"# "+item,"### Weekly Reward Choices","# "+item,
].join("\n");
const parse=quote=>parseSimcExport(sample(quote),"retail");
const data=parse();
assert.deepEqual(data.worn[0].npc,data.bags[0].npc);
assert.equal(data.bags[1].npc,undefined);
assert.equal(data.vault[0].npc,undefined);
assert.deepEqual(data.equipped,{HANDS:159337});
assert.equal(parseSimcExport(sample().replace("12.1.7.71319","1.60.0.12345"),"forever").bags[0].npc,undefined);
for(const orphan of [price+"\n",price+"\n"+price,price+"\n# other",price+"\n### Next"])assert.throws(()=>parse(orphan),/invalid_export/);
assert.throws(()=>parseSimcExport(sample()+"\n"+price,"retail"),/invalid_export/);
for(const invalid of [price+"i#123#1#0",price.replace("10#1","10#1,c#3444#1#0"),price.replace("#1:","#2:"),price.replace("10#","-1#")]){
  assert.deepEqual(parse(invalid).bags[0].npc,[]);
}
const dir=mkdtempSync(tmpdir()+"/test-npc-");
process.env.GILDRA_AUCTION_STATE_DIR=dir;
process.env.AUTH_SECRET=randomUUID();
const original=Date.now,start=Date.UTC(2026,11,8,7);
try {
  Date.now=()=>start;
  const store=inventoryStore("owner","alpha");
  const receipt=store.save(sample(price,start-23*3600000),"UTC");
  assert.equal(receipt.npcPrices,2);
  assert.doesNotMatch(JSON.stringify({...receipt,importId:undefined}),/3445|upgrade_levels|Alpha|159337/);
  for(const time of [start-86400000,start+60000])assert.throws(()=>store.save(sample(price,time),"UTC"),/invalid_export/);
  assert.throws(()=>store.save(sample()),/invalid_export/);
  assert.throws(()=>inventoryStore("other","alpha").read(receipt.importId),/inventory_expired/);
  assert.deepEqual(store.read(receipt.importId).worn,data.worn);
  Date.now=()=>start+3600000;
  assert.throws(()=>store.read(receipt.importId),/inventory_expired/);
} finally {Date.now=original;rmSync(dir,{recursive:true,force:true});}
console.log("Retail NPC import, per-copy binding, privacy and expiration passed");

import {inventoryRanks,matchesEquipped} from "../lib/wow/gearFarm/inventoryRanks.ts";
import {resourceCost} from "../lib/wow/gearFarm/resources.ts";
const tracks=[4,5,6].map(level=>({level,bonusId:12840+level,seasonId:37,group:617,itemLevel:303+level*3,currency:{id:3445,amount:20}}));
const live={tracks:{617:tracks},items:new Map([[159337,{inventoryType:10}]]),
  bonuses:Object.fromEntries(tracks.map(r=>[r.bonusId,{upgrade:r,itemLevel:{squishEra:2,amount:r.itemLevel}}]))};
const ranks=(row,hero=40)=>inventoryRanks(live,row,"HANDS",{hero},{8:{character:321,account:321}}).map(r=>r.upgrade);
for(const {comment,totals} of cases)for(const hero of [0,9,10,19,20,29,30,39,40]){
  const steps=ranks(parse(comment).bags[0],hero);
  assert.deepEqual(steps.map(u=>u.cost),totals.filter(t=>t<=hero));
  assert(steps.every(u=>u.npc&&!u.watermark&&u.crest==="hero"));
}
const row=data.bags[0];
assert.deepEqual(ranks(data.bags[1]).map(u=>u.cost),[0,0]);
assert.deepEqual(ranks(data.vault[0]).map(u=>u.cost),[0,0]);
const [a,b]=row.npc;
for(const npc of [[],[a],[b,a],[a,a],[a,b,b],[a,{...b,currency:3444}],[a,{...b,increment:3}],
    [{...a,discounted:false},b],[a,{...b,cost:21}],[a,{...b,cost:-1}],[a,{...b,cost:0}],[a,{...b,cost:1.5}]]){
  assert.deepEqual(ranks({...row,npc},10),[]);
}
const pair=ranks(row).map(upgrade=>({upgrade}));
assert.throws(()=>resourceCost(pair,{hero:39}),/resource_budget/);
assert.deepEqual(resourceCost(pair,{hero:40}),{hero:40});
const worn={item:{id:159337},slot:{type:"HANDS"},bonus_list:[12844,88],sockets:[{item:{id:5}},{}],
  enchantments:[{enchantment_id:7,enchantment_slot:{id:0}}]};
const good={...row,bonusIds:[88,12844],enchantId:7,gemIds:[5]};
assert(matchesEquipped(good,[worn]));
for(const delta of [{slot:"WRIST"},{id:5},{gemIds:[]},{enchantId:6},{bonusIds:[12845,88]}]){
  assert(!matchesEquipped({...good,...delta},[worn]));
}
console.log("PASS NPC totals against Blizzard Lua, 27 budget cases, 12 rejected schedules and exact worn identity");
