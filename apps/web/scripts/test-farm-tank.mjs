import assert from "node:assert/strict";
import {tankReading} from "../lib/wow/gearFarm/tank.ts";
const row={engine:"SimulationCraft 1210-01 · 8845492",fightLengthSeconds:120,iterations:750,
  tank:{profile:"magic",samples:749,dtps:22000,dtpsStandardError:65,healing:8170,absorption:4800,deaths:0}};
assert.equal(tankReading(row,"magic",750).dtps,22000);
for(const change of [{dtpsStandardError:undefined},{dtpsStandardError:-1},{profile:"melee"},{deaths:750},{dtps:NaN},{samples:750},{absorption:-1},{healing:undefined}])
  assert.throws(()=>tankReading({...row,tank:{...row.tank,...change}},"magic",750));
assert.throws(()=>tankReading(row,"magic",750,"SimulationCraft other"));
assert.throws(()=>tankReading(row,"magic",100));
assert.throws(()=>tankReading({...row,engine:"SimulationCraft 1210-01 · 18428cd"},"magic",750));
assert.throws(()=>tankReading({...row,fightLengthSeconds:60},"magic",750));
console.log("PASS reject incompatible duration, sample count, profile, engine and tank measurements");
import {roleBuild,roleBuildHeader,roleBuildFor,roleEngine} from "../lib/wow/gearFarm/roleEngine.ts";
import {resolveAuctionVariants} from "../lib/wow/auctionVariantResolver.ts";
assert.equal(roleBuildFor("tank",roleBuild),roleBuild);
assert.equal(roleBuildFor("healer",roleBuild),roleBuild);
assert.equal(roleBuildFor("melee"),undefined);
assert.throws(()=>roleBuildFor("tank","12.1.5.00001"));
assert.throws(()=>roleBuildFor("healer","12.1.7.71319"),/farm_rules_update_required/);
const original=globalThis.fetch;
const input={spec:"protection-warrior",characterLevel:90,signal:AbortSignal.timeout(10000),farmBuild:roleBuild,
  parallelBatches:true,batchLimit:64,offers:Array.from({length:32},(_,i)=>({slot:"neck",
    offer:{itemId:100+i,auctionId:0,buyoutCopper:0,contextId:0,quantity:1,bonusIds:[],modifiers:[]}}))};
try{
  let calls=0,mode="ok",refused=0;
  globalThis.fetch=async(_,init)=>{
    ++calls;
    if(mode==="busy" && refused++ < 2)return new Response(null,{status:503,headers:{"Retry-After":"1"}});
    const farm=mode!=="market";
    assert.equal(new Headers(init.headers).get(roleBuildHeader),farm?roleBuild:null);
    const variants=JSON.parse(init.body).variants.map(({key,change})=>({key,itemId:change.itemId,itemLevel:300,stats:{stamina:50}}));
    const headers={"x-gildra-engine":"simulationcraft"};
    if(farm&&mode!=="missingHeader")headers[roleBuildHeader]=roleBuild;
    return Response.json({engine:farm&&mode!=="old"?roleEngine:"SimulationCraft 1210-01 · 18428cd",variants},{headers});
  };
  const page=await resolveAuctionVariants({...input,expectedEngine:roleEngine});
  assert.equal(page.variants.size,32);
  assert.equal(calls,2);
  await resolveAuctionVariants({...input,expectedEngine:roleEngine});
  assert.equal(calls,2);
  for(mode of ["missingHeader","old"])await assert.rejects(resolveAuctionVariants(input),/simulation_version_changed/);
  mode="busy";
  assert.equal((await resolveAuctionVariants({...input,offers:input.offers.slice(0,1)})).variants.size,1);
  assert.equal(refused,3);
  mode="market";
  assert.equal((await resolveAuctionVariants({...input,farmBuild:undefined})).engine,"SimulationCraft 1210-01 · 18428cd");
}finally{globalThis.fetch=original;}
console.log("PASS isolated farm variant batches, missing build header, wrong revision and ordinary market path");
import {compareTankDamage} from "../lib/wow/gearFarm/tankComparison.ts";
const compare=patch=>compareTankDamage({engine:row.engine,before:row.tank,after:{...row.tank,...patch}});
assert.deepEqual(compare({dtps:21700}),{kind:"lower",delta:-300,margin:1.96*130});
assert.equal(compare({dtps:22255}).kind,"higher");
assert.equal(compare({dtps:22254}).kind,"uncertain");
assert.equal(compare({dtps:18000,deaths:1}).kind,"deaths");
for(const patch of [{dtpsStandardError:undefined},{dtpsStandardError:NaN},{samples:99},{profile:"melee"}])
  assert.equal(compare(patch).kind,"unknown");
console.log("PASS conservative damage comparison, deaths and old saved measurements");
import {routeTarget,dungeonPriority} from "../lib/wow/gearFarm/itinerary.ts";
const trial=(profile,delta)=>({engine:row.engine,before:{...row.tank,profile},after:{...row.tank,profile,dtps:row.tank.dtps+delta}});
const mixed=(delta=0)=>{const t=trial("mixed",delta); t.before.samples=t.after.samples=3745; return t;};
const safe={itemId:9,verification:"variant_verified",roleGain:{metric:"stamina",gain:5},tank:[trial("magic",-500),trial("melee",10),mixed()]};
assert(routeTarget(safe));
const probe=structuredClone(safe);
for(const t of probe.tank)t.before.samples=t.after.samples=t.before.profile==="mixed"?495:99;
assert(!routeTarget(probe));
// Restored results must still qualify on the item and EHP, not just on the three fights.
const modeled={...safe,roleGain:{...safe.roleGain,gain:-2,model:{before:10000,after:10050,percent:0.5}}};
assert(routeTarget(modeled));
for(const verification of [undefined,"scaling_unverified","item_level","not_upgrade","simulated"])
  assert(!routeTarget({...safe,verification}));
for(const gain of [0,-5,NaN,Infinity])
  assert(!routeTarget({...safe,roleGain:{...safe.roleGain,gain}}));
for(const change of [{before:0},{after:9990},{percent:0},{percent:NaN},{percent:1},{after:Infinity}])
  assert(!routeTarget({...modeled,roleGain:{...modeled.roleGain,model:{...modeled.roleGain.model,...change}}}));
assert(!routeTarget({...modeled,roleGain:{...modeled.roleGain,gain:NaN}}));
for(const tank of [undefined,[],[trial("magic",0)],[trial("magic",0),trial("magic",0)],
  safe.tank.slice(0,2),[trial("magic",0),trial("melee",0),trial("mixed",0)],
  [trial("magic",0),trial("melee",0),mixed(400)],
  [trial("magic",400),trial("melee",-700),mixed()],[trial("melee",0),mixed(),{...trial("magic",0),after:{...row.tank,deaths:1}}]]){
  const unsafe={...safe,itemId:10,tank};
  assert(!routeTarget(unsafe));
  assert.equal(dungeonPriority([{group:"dungeon",access:"level_condition_met",targets:[safe,unsafe]}])[0].count,1);
}
console.log("PASS route excludes incomplete tank comparisons, deaths and adverse results in any encounter");

import {measureTanks} from "../lib/wow/gearFarm/tank.ts";
import {rankRoleTargets} from "../lib/wow/gearFarm/role.ts";
for(const patch of [{engine:"unknown"},{before:{...row.tank,deaths:undefined}},
  {before:{...row.tank,samples:99},after:{...row.tank,samples:99}}]){
  assert(!routeTarget({...safe,tank:[{...trial("magic",0),...patch},trial("melee",0),mixed()]}));
}
function option(id,slotType,gain) {
  return {variantKey:"base",target:{itemId:id,slotType,verification:"variant_verified",roleGain:{metric:"stamina",gain}},
    candidate:{itemId:id,slotType,eligible:true,inventoryType:slotType==="FEET"?8:9,itemSubclassId:2,
      constraints:{},compatibility:{specId:268},variants:[{key:"base",bonusIds:[12843],resolution:{engine:roleEngine}}]}};
}
async function alternatives(mode,capacity="1",owner) {
  let active=0,peak=0,health=0;
  const calls=[],progress=[],previews=[],controller=new AbortController();
  const options=[option(3,"FEET",30),option(2,"WRIST",20),option(1,"FEET",10),option(4,"FEET",5)];
  options[3].target.tank=safe.tank;
  if(mode.startsWith("repeat")){
    options[2]=option(3,"FEET",10);
    if(mode==="repeatBonus")options[2].candidate.variants[0].bonusIds=[12844];
    if(mode==="repeatEngine")options[2].candidate.variants[0].resolution.engine="other";
  }
  globalThis.fetch=async(url,init)=>{
    if(url.endsWith("/healthz")){
      health++;
      if(capacity==="offline")throw new Error("unavailable");
      if(capacity==="aborted")controller.abort(new Error("cancelled"));
      return new Response(null,{status:capacity==="busy"?503:200,
        headers:{"X-Gildra-Simulation-Concurrency":capacity==="busy"?"2":capacity}});
    }
    const req=JSON.parse(init.body),profile=init.headers["X-Gildra-Tank-Profile"];
    const id=req.gearChanges?.[0].itemId??0;
    assert.equal(req.precision,"auction-finalist");
    const seed=init.headers["X-Gildra-Tank-Seed"];
    calls.push([id,profile,seed]);
    peak=Math.max(peak,++active);
    try{
      if(capacity==="2")await new Promise(resolve=>setTimeout(resolve,profile==="melee"||seed==="31459"?4:1));
    }finally{active--;}
    const tank={...row.tank,profile,samples:749};
    if(!id&&profile==="magic"&&mode==="baseFailed")return new Response(null,{status:503});
    if(!id&&mode==="baseDeath")tank.deaths=1;
    if(mode==="secondRejected"&&id===1&&profile==="melee")tank.dtps+=400;
    if(mode==="secondRejected"&&id===3&&profile==="mixed")tank.dtps+=400;
    if(id===3&&profile==="mixed"){
      if(mode.startsWith("repeat"))tank.dtps+=400;
      if(mode==="mixedRisk")tank.dtps+=400;
      if(mode==="mixedDeath"&&seed==="5187329")tank.deaths=1;
      if(mode==="wrongSeed"&&seed==="2471101")return Response.json({...row,tank},{headers:{"X-Gildra-Engine":"simulationcraft",[roleBuildHeader]:roleBuild,"X-Gildra-Tank-Seed":"31459"}});
    }
    if(id===3&&profile==="magic"){
      if(mode==="repeatError"&&calls.filter(([i,p])=>i===3&&p==="magic").length===1)
        return new Response(null,{status:503});
      if(mode==="cancel")controller.abort(new Error("cancelled"));
      if(mode==="missing")return new Response(null,{status:503});
      if(mode==="overloaded")return new Response(null,{status:503,headers:{"Retry-After":"1"}});
      if(mode==="death")tank.deaths=1;
      if(mode==="worse"||mode==="allBad")tank.dtps+=400;
    }
    if(mode==="allBad"&&id&&id!==2)tank.dtps+=400;
    return Response.json({...row,tank,iterations:750},{headers:{...(seed?{"X-Gildra-Tank-Seed":seed}:{}),"X-Gildra-Engine":"simulationcraft",[roleBuildHeader]:roleBuild}});
  };
  try{
    const {executions:n,cacheHits}=await measureTanks(options,{activeSpecializationId:268,equipment:{equipped_items:[]}},[],"brewmaster-monk",
      controller.signal,p=>progress.push(p),owner,o=>previews.push(o.target.itemId));
    assert.deepEqual(previews.sort(),options.filter(o=>routeTarget(o.target)).map(o=>o.target.itemId).sort());
    assert.equal(health,1);
    assert.equal(active,0);
    assert.equal(peak,capacity==="2" && calls.length>1?2:1);
    assert.equal(n,calls.length);
    if(!owner&&!mode.startsWith("repeat"))assert.equal(cacheHits,0);
    assert.deepEqual(progress.at(-1),{phase:"simulating",completed:n,total:n});
    assert(progress.every((p,i)=>p.completed===i&&p.total>=p.completed));
    if(!owner || !cacheHits) assert.deepEqual(calls.slice(0,7),[[0,"melee",undefined],[0,"magic",undefined],
      ...["31459","739391","2471101","3241701","5187329"].map(seed=>[0,"mixed",seed])]);
    return {options,calls,cacheHits,targets:options.map(o=>o.target).sort(rankRoleTargets)};
  }finally{globalThis.fetch=original;}
}
for(const mode of ["missing","death","worse","mixedRisk","mixedDeath","wrongSeed"]){
  const {targets,calls}=await alternatives(mode);
  assert.deepEqual(calls.map(([id])=>id),[0,3,2,1].flatMap(id=>Array(id===3&&["death","worse"].includes(mode)?2:id===3&&mode==="wrongSeed"?5:7).fill(id)));
  assert.deepEqual(targets.filter(routeTarget).map(t=>t.itemId),[2,1]);
  assert.equal(targets.find(t=>t.slotType==="FEET").itemId,1);
  assert(!targets.find(t=>t.itemId===4).tank);
}
for(const mode of ["safe","baseDeath","baseFailed","allBad"]){
  const {targets,calls}=await alternatives(mode);
  if(mode==="allBad"){
    for(const id of [1,4])assert.deepEqual(calls.filter(c=>c[0]===id).map(c=>c[1]),["melee","magic"]);
    assert.equal(targets.find(t=>t.itemId===3).tank.length,2);
  }
  assert.equal(calls.length,mode==="baseFailed"?19:mode==="allBad"?20:mode==="baseDeath"?11:21);
  assert.deepEqual(targets.filter(routeTarget).map(t=>t.itemId),mode==="safe"?[3,2]:mode==="allBad"?[2]:[]);
}
await assert.rejects(alternatives("cancel"),/cancelled/);
console.log("PASS tank alternatives, three baselines, slot order, fallback, cancellation and no stale trials");
for(const capacity of ["1","2"]){
  const {targets,calls}=await alternatives("secondRejected",capacity);
  assert.deepEqual(targets.filter(routeTarget).map(t=>t.itemId),[2,4]);
  assert.deepEqual(calls.filter(([id])=>id===1).map(c=>c[1]),["melee","magic"]);
  assert.equal(calls.filter(([id])=>id===4).length,7);
  assert.equal(targets.find(t=>t.itemId===4).tank[2].after.samples,3745);
}
for(const mode of ["safe","worse","missing","baseFailed","baseDeath","mixedDeath","mixedRisk","wrongSeed","allBad"]){
  const serial=await alternatives(mode);
  const parallel=await alternatives(mode,"2");
  assert.deepEqual(parallel.targets,serial.targets);
  // Order within each slot must match serial execution, including retries.
  for(const ids of [[0],[3,1,4],[2]]){
    const inSlot=([id])=>ids.includes(id);
    const actual=parallel.calls.filter(inSlot);
    if(mode==="wrongSeed" && ids.includes(3)){
      // The next seed may already be in flight when the third echo fails.
      const mixed=actual.filter(([id,p])=>id===3 && p==="mixed");
      assert.deepEqual(mixed.map(c=>c[2]),["31459","739391","2471101","3241701"].slice(0,mixed.length));
      assert(mixed.length===3 || mixed.length===4);
      assert.deepEqual(actual.filter(c=>c[2]!=="3241701"||c[0]!==3),serial.calls.filter(inSlot));
    }else assert.deepEqual(actual,serial.calls.filter(inSlot));
  }
  if(mode==="safe")assert(parallel.calls.findIndex(([id])=>id===2) <
    parallel.calls.findLastIndex(([id])=>id===3));
}
for(const capacity of ["offline","busy","3","0","unknown"])await alternatives("safe",capacity);
await assert.rejects(alternatives("safe","aborted"),/cancelled/);
await assert.rejects(alternatives("cancel","2"),/cancelled/);
console.log("PASS bounded tank concurrency, serial parity, out-of-order streams, degraded health and cancellation");

await assert.rejects(alternatives("overloaded","2"),/simulation_busy/);
console.log("PASS a rejected worker admission cannot promote the runner-up");

for(const capacity of ["1","2"]){
  for(const [mode,hits,runs] of [["repeat",7,7],["repeatBonus",0,14],["repeatError",6,8],["repeatEngine",0,7]]){
    const {options,cacheHits,calls}=await alternatives(mode,capacity);
    assert.equal(cacheHits,hits,mode);
    assert.equal(calls.filter(([id])=>id===3).length,runs,mode);
    if(mode==="repeatEngine")assert(!options[2].target.tank);
    else{
      assert.equal(options[2].target.tank.length,3);
      if(mode==="repeat")assert.deepEqual(options[2].target.tank,options[0].target.tank);
    }
    assert(routeTarget(options[3].target));
  }
}
console.log("PASS identical tank streams reuse validated readings within one search only");

const coldOwner=await alternatives("safe","1","first");
const repeatOwner=await alternatives("safe","1","first");
assert.equal(repeatOwner.calls.length,1);
assert.deepEqual(repeatOwner.targets,coldOwner.targets);
assert.equal(repeatOwner.cacheHits,coldOwner.calls.length-1);
assert.equal((await alternatives("safe","1","second")).cacheHits,0);

import {mkdtempSync,readFileSync,readdirSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {randomUUID} from "node:crypto";
const stateDir=mkdtempSync(join(tmpdir(),"tank-archive-"));
const originalNow=Date.now;
const start=originalNow();
process.env.AUTH_SECRET=randomUUID();
process.env.GILDRA_AUCTION_STATE_DIR=stateDir;
try{
  const owner="private-tank-test";
  const first=await alternatives("safe","2",owner);
  const dir=join(stateDir,"gear-farm-v3");
  const file=readFileSync(join(dir,readdirSync(dir)[0]));
  for(const field of ["dtps",owner,"brewmaster-monk"])assert(!file.includes(field));
  Date.now=()=>start+10*60_000;
  const resumed=await alternatives("safe","2",owner);
  assert.equal(resumed.calls.length,1);
  assert.deepEqual(resumed.targets,first.targets);
  assert.equal((await alternatives("safe","2","different")).cacheHits,0);
  assert.equal((await alternatives("baseDeath","2",owner)).cacheHits,0);
  Date.now=()=>start+42*60_000;
  assert.equal((await alternatives("safe","2",owner)).cacheHits,0);
  console.log("PASS encrypted tank readings, live baseline mismatch, expiry and owner isolation");
}finally{
  Date.now=originalNow;
  rmSync(stateDir,{recursive:true,force:true});
}
