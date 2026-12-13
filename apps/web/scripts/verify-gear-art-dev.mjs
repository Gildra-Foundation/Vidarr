// One throttled request per distinct Forever dungeon icon. Redirects are forbidden.
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {setTimeout as delay} from "node:timers/promises";
import sharp from "sharp";
import {pickerRecord} from "../lib/forever/database/picker.ts";

const output=process.argv[2];
assert(output,"Specify an existing evidence directory");
const origin="https://dev.wowarcana.com",rows=[],files=new Map();
const sha=data=>createHash("sha256").update(data).digest("hex");
const load=filename=>JSON.parse(readFileSync(new URL("../../../scripts/forever-auction/"+filename+".json",import.meta.url)));
const fixed=load("verified-loot"),rolls=load("suffix-drops");
assert.equal(fixed.catalog,rolls.catalog);
const items=new Set([...Object.values(fixed.sources).flatMap(zone=>zone.drops),...Object.values(rolls.sources).flat()].map(row=>row.id));
for(const id of items){
  const r=await pickerRecord(id);
  assert.equal(r?.id,id);
  assert.equal(r.edition,"forever");
  const path=r.localIcon;
  assert.match(path,/^\/images\/wow\/forever\/icons\/(?:[0-9]+\.webp|item-\d+\.jpg)$/);
  if(!files.has(path)){
    const bytes=readFileSync(new URL("../public"+path,import.meta.url));
    await delay(175);
    const reply=await fetch(origin+path,{redirect:"error",signal:AbortSignal.timeout(20000)});
    assert.equal(reply.status,200,path);
    const contentType=reply.headers.get("content-type");
    assert.equal(contentType,path.endsWith(".webp")?"image/webp":"image/jpeg",path);
    const live=Buffer.from(await reply.arrayBuffer());
    assert(sha(live)===sha(bytes),path);
    const {info}=await sharp(live).raw().toBuffer({resolveWithObject:true});
    assert(info.width>=32&&info.height>=32&&info.channels>=3,path);
    files.set(path,{status:reply.status,contentType,sha256:sha(live),width:info.width,height:info.height});
    if(files.size%50===0)console.log(files.size,"files");
  }
  rows.push({id,path});
}
writeFileSync(join(output,"forever-dev-art.json"),JSON.stringify({origin,catalog:fixed.catalog,rows,files:Object.fromEntries(files)},null,2)+"\n");
console.log("PASS",rows.length,"items,",files.size,"distinct identical decoded DEV files");
