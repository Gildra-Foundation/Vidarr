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
