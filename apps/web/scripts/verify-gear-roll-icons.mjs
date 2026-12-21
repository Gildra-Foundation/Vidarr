import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import sharp from "sharp";
import {pickerRecord} from "../lib/forever/database/picker.ts";

const output=process.argv[2];
assert(output,"Specify an existing report directory");
const file=new URL("../../../scripts/forever-auction/suffix-drops.json",import.meta.url);
const {sources}=JSON.parse(readFileSync(file));
const ids=[...new Set(Object.values(sources).flat().map(x=>x.id))];
assert.equal(ids.length,40);
const rows=[];
for(const id of ids){
  const record=await pickerRecord(id);
  const path=record?.localIcon;
  assert.equal(record?.edition,"forever");
  assert(path?.startsWith("/images/wow/forever/icons/"));
  const bytes=readFileSync(new URL("../public"+path,import.meta.url));
  const {info}=await sharp(bytes).raw().toBuffer({resolveWithObject:true});
  assert(info.width>=32&&info.height>=32&&info.channels>=3);
  rows.push({id,path,width:info.width,height:info.height,sha256:createHash("sha256").update(bytes).digest("hex")});
}
writeFileSync(join(output,"forever-roll-icons.json"),JSON.stringify(rows,null,2)+"\n");
console.log("PASS",rows.length,"decoded Forever random property icons");
