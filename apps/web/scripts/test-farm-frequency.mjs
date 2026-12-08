import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {farmTimes,frequency,selectedRates} from "../lib/wow/gear/dropFrequency.ts";
const read=path=>JSON.parse(readFileSync(new URL(path,import.meta.url)));
const book=read("../data/wow/forever/observed-rates.json");
const loot=read("../../../scripts/forever-auction/verified-loot.json");
let count=0;
assert.equal(Object.keys(book).length,28);
for(const [location,zone] of Object.entries(book)){
  assert(Object.keys(zone.samples).length>0);
  for(const key of Object.keys(zone.samples)){
    const [npcId,id]=key.split("/").map(Number);
    assert(loot.sources[location].drops.some(d=>d.id===id&&d.npcId===npcId));
    const rate=frequency(book,{location,npcId},{id});
    assert(rate?.kills>0&&rate.percent>0&&rate.percent<=100);
    assert.equal(frequency(book,{location,npcId},{id,randomSuffix:1}),undefined);
    count++;
  }
}
const a={slot:"Neck",item:{id:18397},sources:[{location:"dire-maul",npcId:11487}]};
const b={slot:"Finger1",item:{id:18314},sources:[{location:"dire-maul",npcId:11492}]};
assert.deepEqual(selectedRates(book,[a,a]),{"dire-maul":{source:"dire-maul",samples:{"11487/18397":[19.9,836,8]}}});
assert.deepEqual(selectedRates(book,[{...a,item:{id:18397,randomSuffix:5}}]),{});
const table=(x,y)=>farmTimes(book,[a,b],{"dire-maul/11487":x,"dire-maul/11492":y},[]).estimates;
assert.deepEqual(table("","0").map(x=>x.mean),[null,null]);
assert.equal(table("10","20")[0].slot,"Neck");
assert.equal(table("15","5")[0].slot,"Finger1");
assert(Math.abs(table("10","20")[0].mean-10/.199)<1e-8);
assert.equal(table("1500","2.5")[0].mean,null);
assert.equal(farmTimes(book,[a,b],{},[18314]).attempts.size,1);
assert.equal(farmTimes(book,[a,{...a,slot:"Neck2"}],{},[]).attempts.size,1);
assert.equal(frequency(book,{location:"dire-maul",npcId:11492},a.item),undefined);
assert.equal(frequency(book,{location:"__proto__",npcId:11487},a.item),undefined);
console.log("PASS",count,"exact source frequencies, missing inputs, owned items, time and ordering");
