// Confirm both locales and zone identity before including any translated boss name.
import assert from "node:assert/strict";
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {dropBossName} from "../components/wow/forever/dropBossNames.ts";
import {instanceName} from "../components/wow/forever/instanceLocalization.ts";

const [dir,out]=process.argv.slice(2);
assert(dir&&out,"Pass the tooltip directory and report directory");
const table=JSON.parse(readFileSync(new URL("../../../scripts/forever-auction/verified-loot.json",import.meta.url)));
const seen=new Map();
for(const zone of Object.values(table.sources))for(const drop of zone.drops){
  const ru=dropBossName(drop,"ru"),en=dropBossName(drop,"en"),id=drop.npcId;
  if(ru===instanceName(en,"ru"))continue;
  const record={id,en,ru,zone:zone.zoneId};
  if(seen.has(id)){
    assert.deepEqual(seen.get(id),record);
    continue;
  }
  for(const [locale,expected] of [[0,en],[7,ru]]){
    const data=JSON.parse(readFileSync(join(dir,id+"-"+locale+".json")));
    assert.equal(data.name,expected);
    assert.equal(data.map.zone,record.zone);
  }
  seen.set(id,record);
}
const rows=Array.from(seen.values()).sort((a,b)=>a.id-b.id);
assert.equal(rows.length,178);
const source="https://nether.wowhead.com/tooltip/npc/{id}?dataEnv=4&locale={0,7}";
writeFileSync(join(out,"forever-boss-names.json"),JSON.stringify({source,rows},null,2)+"\n");
console.log("PASS",rows.length,"NPCs verified by English name, Russian name, ID and zone");
