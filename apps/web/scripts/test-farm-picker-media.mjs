import assert from "node:assert/strict";
import {existsSync,readFileSync} from "node:fs";
import {pickerRecord} from "../lib/forever/database/picker.ts";
const rows=JSON.parse(readFileSync("../../scripts/forever-auction/verified-loot.json"));
const ids=new Set(Object.values(rows.sources).flatMap(s=>s.drops.map(d=>d.id)));
let local=0;
for(const id of ids){
  const r=await pickerRecord(id);
  assert.equal(r?.id,id);
  assert.equal(r.edition,"forever");
  assert(r.name.en&&r.localIcon,String(id));
  if(r.localIcon){assert(existsSync("public"+r.localIcon));local++;}
}
assert.equal((await pickerRecord(18397)).localIcon,"/images/wow/forever/icons/133294.webp");
assert((await pickerRecord(18397)).attributes.some(x=>x.name.en==="Intellect"&&x.value===10));
assert.equal(await pickerRecord(999999999),null);
console.log("PASS Forever item media",ids.size,"verified drops with artwork,",local,"local");
for(const [id,name,file] of [[12709,"Pip's Skinner",135343],[22403,"Nacreous Shell Necklace",133297]]){
  const row=await pickerRecord(id);
  assert.equal(row.name.en,name);
  assert.equal(row.localIcon,`/images/wow/forever/icons/${file}.webp`);
}
