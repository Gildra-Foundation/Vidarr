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
assert.deepEqual(book["alcaz-prison"].samples["257016/276740"],[32.6,3248,4]);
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
const rare={slot:"Finger1",item:{id:18345},sources:[{location:"dire-maul",npcId:11467}]};
const subset=selectedRates(book,[rare]);
assert.deepEqual(subset,{"dire-maul":{source:"dire-maul",samples:{"11467/18345":[36.2,814,19,1]}}});
const path="dire-maul/11467";
const times=farmTimes(subset,[rare],{[path]:"25"},[]);
assert.equal(times.attempts.get(path).rare,true);
assert.equal(times.estimates[0].mean,2500/36.2);
assert.equal(farmTimes(subset,[rare],{},[]).estimates[0].mean,null);
for(const suffix of [[0],[2],[1,1],["1"]]){
  subset["dire-maul"].samples["11467/18345"]=[36.2,814,19,...suffix];
  assert.equal(frequency(subset,rare.sources[0],rare.item),undefined);
}
console.log("PASS rare boss sample, per-kill duration and invalid flags");
import {foreverRaids,raidEncounters} from "../components/wow/forever/instanceData.ts";
const raids=read("../../../scripts/forever-auction/raid-evidence.json");
assert.deepEqual(Object.keys(raids).sort(),foreverRaids.map(r=>r.id).sort());
for(const {id,bosses} of foreverRaids){
  assert.equal(new Set(raidEncounters[id]).size,bosses);
  assert.deepEqual(raids[id].encounters,raidEncounters[id]);
}
assert.equal(raidEncounters["barrow-deeps"][0],"Chillhowl");
assert(raidEncounters["hyjal-summit"].includes("Nythus the Dreambound"));
console.log("PASS all 22 Forever raid encounters match the loot auditor");
import {instanceName} from "../components/wow/forever/instanceLocalization.ts";
assert.equal(instanceName("Lord Valthalak","ru"),"Лорд Вальтхалак");
assert.equal(instanceName("Lord Valthalak","en"),"Lord Valthalak");
assert.equal(instanceName("Lord Hel'nurath","ru"),"Лорд Хел'нурат");
assert.equal(instanceName("Lyn the Ignored","ru"),"Lyn the Ignored");
import {dropBossName} from "../components/wow/forever/dropBossNames.ts";
const localized=new Set(),allBosses=new Set();
for(const zone of Object.values(loot.sources))for(const drop of zone.drops){
  const en=drop.boss.trim().replaceAll('\\"','"');
  assert.equal(dropBossName(drop,"en"),en);
  allBosses.add(drop.npcId);
  const ru=dropBossName(drop,"ru");
  if(ru!==en){
    assert.match(ru,/[а-яё]/i);
    localized.add(drop.npcId);
  }
}
assert.equal(allBosses.size,237);
assert.equal(localized.size,188);
assert.equal(dropBossName({npcId:10502,boss:"Lady Illucia Barov"},"ru"),"Леди Иллюсия Баров");
assert.equal(dropBossName({npcId:10502,boss:"Other identity"},"ru"),"Other identity");
assert.equal(dropBossName({npcId:10504,boss:"Lady Illucia Barov"},"ru"),"Lady Illucia Barov");
console.log("PASS 188 localized Forever bosses and canonical English for all 237 NPCs");
assert.deepEqual(book["blackrock-spire"].samples["10430/12709"],[19.3,3468,12]);
assert.deepEqual(book.stratholme.samples["10997/22403"],[17.9,2173,4]);
