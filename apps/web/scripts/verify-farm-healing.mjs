// Feed a directory with raw SimC spell_query=spell.id=<id> output named by ID.
import {readFileSync} from "node:fs";
import {join} from "node:path";
import assert from "node:assert/strict";
import {healingBooks} from "../lib/wow/gearFarm/healing.ts";
const files=new Map();
function read(id){
  if(!files.has(id)){
    const raw=readFileSync(join(process.argv[2],String(id)),"utf8");
    assert(raw.includes("12.1.7.71319 Live")&&raw.includes("2353129")&&raw.includes("(id="+id+")"),"unknown SimC revision or spell ID "+id);
    files.set(id,raw);
  }
  return files.get(id);
}
const rows=[];
for(const [spec,spells] of Object.entries(healingBooks))for(const spell of spells){
  const cast=read(spell.id),effect=read(spell.effect??spell.id);
  const values=[...effect.matchAll(/SP Coefficient: ([\d.]+)/g)].map(m=>Number(m[1]));
  const costs=[...cast.matchAll(/^Resource +: ([\d.]+)% Base Mana/gm)].map(m=>Number(m[1]));
  const charges=cast.match(/^Charges +: (\d+) \(([\d.]+) seconds cooldown\)/m);
  const cooldown=Number(charges?.[2]??cast.match(/^Cooldown +: ([\d.]+) seconds/m)?.[1]??0);
  assert(costs.includes(spell.cost),"mana "+spell.id);
  assert.equal(Number(cast.match(/^Cast Time +: ([\d.]+) seconds/m)?.[1]??0),spell.cast,"cast "+spell.id);
  assert.equal(cooldown,spell.cd??0,"cooldown "+spell.id);
  assert.equal(Number(charges?.[1]??1),spell.charges??1,"charges "+spell.id);
  for(const coeff of [spell.direct,spell.shield,spell.periodic?.[0]].filter(Boolean))assert(values.includes(coeff),"coefficient "+spell.id);
  if(spell.periodic){
    assert(effect.includes("Periodic Heal (8): every "+spell.periodic[1]+" seconds"));
    assert(effect.includes("Spell Haste Affects Periodic"));
    assert.equal(Number(effect.match(/^Duration +: ([\d.]+) seconds/m)?.[1]),spell.periodic[2]);
  }
  rows.push({spec,...spell});
}
console.log(JSON.stringify({version:"SimulationCraft 1210-01 2353129",source:"spell_query",files:files.size,rows},null,2));
