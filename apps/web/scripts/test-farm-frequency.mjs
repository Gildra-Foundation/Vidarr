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
for(const [zone,ru] of [["Ruins of Lordaeron", "Руины Лордерона"], ["The Hall of Thanes", "Чертоги танов"]]){
  assert.equal(instanceName(zone,"ru"),ru);
  assert.equal(instanceName(zone,"en"),zone);
}
assert.equal(dropBossName({npcId:261319,boss:"Durgen Dirgehammer"},"ru"),"Дурген Горемолот");
assert.equal(dropBossName({npcId:250660,boss:"The Baron"},"ru"),"Барон");
assert.equal(dropBossName({npcId:261319,boss:"The Baron"},"ru"),"The Baron");
assert.equal(dropBossName({npcId:10812,boss:"Balnazzar"},"ru"),"Balnazzar");
const localized=new Set(),allBosses=new Set(),raidBosses=new Set();
for(const zone of Object.values(loot.sources))for(const drop of zone.drops){
  const en=drop.boss.trim().replaceAll('\\"','"');
  assert.equal(dropBossName(drop,"en"),en);
  if(zone.kind==="raid"){
    raidBosses.add(drop.npcId??"encounter-"+drop.encounterId);
    continue;
  }
  allBosses.add(drop.npcId);
  const ru=dropBossName(drop,"ru");
  if(ru!==en){
    assert.match(ru,/[а-яё]/i);
    localized.add(drop.npcId);
  }
}
assert.equal(allBosses.size,238);
assert.equal(raidBosses.size,19);
assert.equal(localized.size,198);
assert.equal(dropBossName({npcId:10502,boss:"Lady Illucia Barov"},"ru"),"Леди Иллюсия Баров");
assert.equal(dropBossName({npcId:10502,boss:"Other identity"},"ru"),"Other identity");
assert.equal(dropBossName({npcId:10504,boss:"Lady Illucia Barov"},"ru"),"Lady Illucia Barov");
console.log("PASS 198 localized Forever bosses and canonical English for all 238 NPCs");
assert.deepEqual(book["blackrock-spire"].samples["10430/12709"],[19.3,3468,12]);
assert.deepEqual(book.stratholme.samples["10997/22403"],[17.9,2173,4]);

import {withItemCounts} from "../lib/wow/gear/dropFrequency.ts";
const counts=read("../data/wow/forever/item-counts.json");
const reviewed=read("../../../scripts/fixtures/forever-rate-review.json").rows;
const paired=withItemCounts(book,counts);
let extra=0;
for(const {slug:location,id,npcId,url,samples,friendly} of reviewed){
  const source={location,npcId},target={slot:"MainHand",item:{id},sources:[source]};
  const subset=selectedRates(paired,[target,target]);
  assert.equal(frequency(book,source,target.item),undefined);
  if(!samples.neverff){
    assert.deepEqual(subset,{});
    continue;
  }
  const [seen,kills]=samples.neverff;
  assert.deepEqual(friendly,loot.sources[location].drops.find(x=>x.id===id&&x.npcId===npcId).friendly??[]);
  assert.deepEqual(subset,{[location]:{source:book[location].source,samples:{},counts:{[npcId+"/"+id]:{seen,kills,href:url}}}});
  const sample=frequency(subset,source,target.item);
  assert.equal(sample.percent,100*(seen/kills));
  assert.equal(sample.href,url);
  assert(sample.lower<sample.percent&&sample.upper>sample.percent&&sample.upper<100);
  if(id===13505){
    assert.equal(sample.lower.toFixed(3),"0.028");
    assert.equal(sample.upper.toFixed(3),"0.368");
  }
  const minutes={[location+"/"+npcId]:"25"};
  assert.equal(farmTimes(subset,[target],minutes,[]).estimates[0].mean,25*kills/seen);
  assert.equal(farmTimes(subset,[target],minutes,[id]).estimates.length,0);
  assert.equal(frequency(paired,source,{id,randomSuffix:15}),undefined);
  assert.equal(frequency(paired,{...source,npcId:1},target.item),undefined);
  extra++;
}
assert.equal(extra,3);
assert.equal(Object.values(counts).flatMap(zone=>Object.keys(zone)).length,extra);
assert.throws(()=>withItemCounts(book,{unknown:{}}));
assert.throws(()=>withItemCounts(book,{stratholme:{"10997/22403":{}}}));
assert.deepEqual(selectedRates(paired,[a,b]),selectedRates(book,[a,b]));
for(const diff of [{seen:0},{seen:1.1},{seen:767},{kills:NaN},{kills:-1},{href:"https://azeroth.wiki/forever/items/a?test"}]){
  const broken=structuredClone(paired);
  Object.assign(broken.uldaman.counts["6906/9401"],diff);
  assert.equal(frequency(broken,{location:"uldaman",npcId:6906},{id:9401}),undefined);
}
console.log("PASS three item samples, exact times, Wilson limits, 101 gaps and no duplicate or borrowed observations");

const terrace="shapers-terrace";
const chest={slot:"Chest",item:{id:280027},sources:loot.sources[terrace].drops
  .filter(row=>row.id===280027).map(row=>({...row,location:terrace}))};
const options=farmTimes(book,[chest],{[terrace+"/262297"]:"10"},[]);
assert.equal(options.attempts.size,3);
assert.equal(options.estimates.length,3);
assert.equal(options.estimates[0].source.boss,"Snowtalon");
assert.equal(options.estimates[0].mean,1000/48.5);
const king=options.estimates.find(row=>row.source.boss==="King Op");
assert.equal(king.mean,null);
assert.equal(king.sample.rare,true);
assert.equal(king.sample.kills,22);
assert.equal(king.sample.percent,54.5);
assert.equal(king.sample.href,king.source.evidence);
assert.equal(farmTimes(book,[chest],{},[280027]).estimates.length,0);
assert.equal(frequency(book,king.source,{id:280031}),undefined);
console.log("PASS independent Terrace routes including rare King Op");

import {withWowheadRates} from "../lib/wow/gear/dropFrequency.ts";
const wowhead=read("../data/wow/forever/wowhead-rates.json");
const combined=withWowheadRates(paired,wowhead);
let published=0,unknown=0;
for(const {slug:location,id,npcId,samples} of reviewed){
  if(samples.neverff)continue;
  const source={location,npcId},item={id},key=npcId+"/"+id;
  const target={slot:"Neck",item,sources:[source]};
  const subset=selectedRates(combined,[target,target]);
  const rate=wowhead[location]?.[key];
  if(!rate){
    assert.deepEqual(subset,{});
    unknown++;
    continue;
  }
  assert(loot.sources[location].drops.some(d=>d.id===id&&d.npcId===npcId));
  assert.deepEqual(subset,{[location]:{source:book[location].source,samples:{},wowhead:{[key]:rate}}});
  assert.deepEqual(frequency(subset,source,item),{...rate,rare:false,provider:"Wowhead"});
  assert.equal(frequency(subset,source,{id,randomSuffix:1}),undefined);
  assert.equal(frequency(subset,{...source,npcId:1},item),undefined);
  const minutes={[location+"/"+npcId]:"10"};
  assert.equal(farmTimes(subset,[target],minutes,[]).estimates[0].mean,1000/rate.percent);
  assert.equal(farmTimes(subset,[target],minutes,[id]).estimates.length,0);
  published++;
}
assert.equal(published,36);
assert.equal(unknown,65);
assert.equal(Object.values(wowhead).flatMap(zone=>Object.keys(zone)).length,published);
const heart=wowhead.scholomance["10506/13960"];
assert.deepEqual(heart,{percent:18.96,href:"https://www.wowhead.com/forever/item=13960/heart-of-the-fiend"});
for(const patch of [{percent:0},{percent:NaN},{percent:101},{href:"https://www.wowhead.com/classic/item=13960/heart-of-the-fiend"},{href:heart.href.replace("13960","13961")},{href:"javascript:alert(1)"}]){
  const records={"10506/13960":{...heart,...patch}};
  assert.throws(()=>withWowheadRates(paired,{scholomance:records}));
  assert.equal(frequency({scholomance:{source:"scholomance",samples:{},wowhead:records}},{location:"scholomance",npcId:10506},{id:13960}),undefined);
}
for(const [zone,key] of [["uldaman","6906/9401"],["dire-maul","11487/18397"]]){
  const href=heart.href.replace("13960",key.split("/")[1]);
  assert.throws(()=>withWowheadRates(paired,{[zone]:{[key]:{percent:5,href}}}));
}
console.log("PASS",published,"Wowhead rates without invented counts,",unknown,"unpublished pairs");

import {withRaidRates} from "../lib/wow/gear/dropFrequency.ts";
const raidSnapshot=read("../data/wow/forever/raid-rates.json");
const allRates=withRaidRates(combined,raidSnapshot);
const coverage={};
for(const [location,zone] of Object.entries(raidSnapshot)){
  let counted=0,rounded=0,missing=0;
  for(const drop of loot.sources[location].drops){
    const src={...drop,location},item={id:drop.id};
    const target={slot:"Wrist",item,sources:[src]};
    const subset=selectedRates(allRates,[target,target]);
    const sample=frequency(allRates,src,item);
    assert.deepEqual(frequency(subset,src,item),sample);
    if(!sample){
      missing++;
      assert.deepEqual(subset,{});
      assert.equal(farmTimes(allRates,[target],{},[]).attempts.size,0);
      continue;
    }
    assert.equal(Object.keys(subset[location].raid).length,1);
    assert.equal(frequency(allRates,{...src,npcId:9999999},item),undefined);
    assert.equal(frequency(allRates,src,{...item,randomSuffix:1}),undefined);
    if(src.npcId===null)assert.equal(frequency(allRates,{...src,encounterId:0},item),undefined);
    assert(sample.percent>0&&sample.percent<=100);
    if(sample.provider==="60.tools"){
      counted++;
      assert(sample.seen>0&&sample.seen<=sample.kills);
      assert.equal(new URL(sample.href).hostname,"www.60.tools");
      assert.equal(sample.percent,100*(sample.seen/sample.kills));
    }else{
      rounded++;
      assert.equal(sample.provider,"NeverFF");
      assert.equal(sample.href,"https://www.neverff.com/wow-forever/raids/"+location);
      assert(!("kills" in sample));
    }
  }
  assert.equal(counted+rounded,Object.keys(zone).length);
  coverage[location]=[counted,rounded,missing];
}
assert.deepEqual(coverage,{"onyxias-lair":[17,0,0],"barrow-deeps":[29,10,11],"hyjal-summit":[86,31,74]});
for(const record of [{percent:101},{percent:0},{seen:2,kills:1,anchor:"onyxia"},{seen:1,kills:2,anchor:"a?"}]){
  const bad=withRaidRates({},{"onyxias-lair":{"10184/279047":record}});
  assert.equal(frequency(bad,{location:"onyxias-lair",npcId:10184},{id:279047}),undefined);
}
console.log("PASS raid routes by counts, published rates and unknown",coverage);
