import assert from "node:assert/strict";
import {tankReading} from "../lib/wow/gearFarm/tank.ts";
const row={engine:"SimulationCraft 1210-01 · 2353129",fightLengthSeconds:120,iterations:750,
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
const original=globalThis.fetch;
const input={spec:"protection-warrior",characterLevel:90,signal:AbortSignal.timeout(10000),farmBuild:roleBuild,
  parallelBatches:true,batchLimit:64,offers:Array.from({length:32},(_,i)=>({slot:"neck",
    offer:{itemId:100+i,auctionId:0,buyoutCopper:0,contextId:0,quantity:1,bonusIds:[],modifiers:[]}}))};
try{
  let calls=0,mode="ok";
  globalThis.fetch=async(_,init)=>{
    ++calls;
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
const safe={itemId:9,roleGain:{metric:"stamina",gain:5},tank:[trial("magic",-500),trial("melee",10)]};
assert(routeTarget(safe));
for(const tank of [undefined,[],[trial("magic",0)],[trial("magic",0),trial("magic",0)],
  [trial("magic",400),trial("melee",-700)],[trial("melee",0),{...trial("magic",0),after:{...row.tank,deaths:1}}]]){
  const unsafe={...safe,itemId:10,tank};
  assert(!routeTarget(unsafe));
  assert.equal(dungeonPriority([{group:"dungeon",access:"level_condition_met",targets:[safe,unsafe]}])[0].count,1);
}
console.log("PASS route excludes incomplete tank comparisons, deaths and adverse results in either encounter");
