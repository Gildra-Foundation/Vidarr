// No external requests. Exercise the real session boundary and archive with temporary inputs.
import {registerHooks} from "node:module";
import {createHash,randomUUID} from "node:crypto";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {mkdtempSync,rmSync} from "node:fs";
import assert from "node:assert/strict";
import {gearOwner} from "../lib/wow/gear/owner.ts";
import {saveReplay} from "../lib/wow/gear/rotationReplay.ts";
import {auctionGearProfileFingerprint} from "../lib/wow/auctionGearFingerprint.ts";
const dir=mkdtempSync(join(tmpdir(),"replay-route-"));
process.env.GILDRA_AUCTION_STATE_DIR=dir;
process.env.AUTH_SECRET=randomUUID();
const actor=randomUUID();
const snapshot={activeSpecializationId:72,activeTalentLoadout:"A",equipment:{},profile:{},specializations:{}};
const state=globalThis.__gearReplay={snapshot};
const hooks=registerHooks({resolve(name,context,next){
  const stub={
    "@/auth":"export async function auth(){return globalThis.__gearReplay.session}",
    "@/lib/wow/battleNetCharacters":"export async function getBattleNetCharacterBySlug(){return {id:123}}",
    "@/lib/wow/battleNetCharacterDetails":"export async function getBattleNetSimulationSnapshot(){return globalThis.__gearReplay.snapshot}",
  }[name];
  return stub?{shortCircuit:true,url:"data:text/javascript,"+encodeURIComponent(stub)}:next(name,context);
}});
const original=globalThis.fetch;
try{
  const {POST}=await import("../app/api/wow/gear-replay/route.ts");
  const owner=createHash("sha256").update("battle-net:"+actor).digest("hex");
  const policy={version:1,edition:"retail",spec:"fury-warrior",mode:"priority",movementYards:28,queueLagMs:150,trinkets:true,consumables:false,buffs:[],
    rules:[{ability:"bloodthirst",conditions:[]}]};
  const calls=[];
  const engine="SimulationCraft test";
  let release,holdNext;
  globalThis.fetch=async (url,options)=>{
    const payload=JSON.parse(options.body);
    calls.push(payload);
    if(calls.length===1||holdNext){
      holdNext=false;
      await new Promise(resolve=>{release=resolve;});
    }
    const dps=payload.armory.equipment.marker+(payload.combatPolicy?100:0);
    return Response.json({engine,iterations:750,dpsMean:dps,dps,dpsError:5,confidence:95},{headers:{"x-gildra-engine":"simulationcraft"}});
  };
  for(const source of ["auction","farm"]){
    const scenarioPolicy={...policy};
    if(source==="farm"){
      delete scenarioPolicy.movementYards;
      scenarioPolicy.invulnerableSeconds=6;
    }
    const pair=[1,2].map(n=>saveReplay(owner,{source,spec:policy.spec,engine,characterSlug:"fixture",
      fingerprint:auctionGearProfileFingerprint(snapshot),equipment:{marker:n},changes:[{slot:"neck",itemId:n}],
      encounter:{scenario:"single-target",fightLengthSeconds:120,targets:1,combatPolicy:n===2?scenarioPolicy:undefined}}));
    const post=(body=pair,headers={})=>POST(new Request("http://localhost/api/wow/gear-replay",{method:"POST",headers,body:JSON.stringify(body)}));
    state.session=undefined;
    assert.equal((await post()).status,401);
    state.session={battleNetAccessToken:"wrong"};
    assert.equal((await post()).status,409);
    state.session={battleNetAccessToken:actor};
    assert.equal((await post(pair,{"sec-fetch-site":"cross-site"})).status,403);
    assert.equal((await post("a".repeat(513))).status,413);
    assert.equal((await post([pair[0],pair[0]])).status,409);
    assert.equal((await post({...pair,gearChanges:[]})).status,409);
    state.snapshot={...snapshot,activeTalentLoadout:"B"};
    assert.equal((await post()).status,409);
    state.snapshot=snapshot;
    const pending=post();
    if(source==="auction"){
      await new Promise(resolve=>setImmediate(resolve));
      assert.equal((await post()).status,429);
      release();
    }
    const result=await pending;
    assert.equal(result.status,200);
    assert.deepEqual((await result.json()).rows.map(r=>r.dps),[[1,2],[101,102]]);
    assert.deepEqual(calls.slice(-4).map(r=>r.combatPolicy?.queueLagMs),[undefined,undefined,150,150]);
    for(const key of ["movementYards","invulnerableSeconds"]){
      assert.deepEqual(calls.slice(-4).map(r=>r.combatPolicy?.[key]),[undefined,undefined,scenarioPolicy[key],scenarioPolicy[key]]);
    }
    assert.deepEqual(calls.slice(-4).map(r=>[r.actionListMode,r.gearChanges[0].itemId]),
      [["native",1],["native",2],["gear-policy",1],["gear-policy",2]]);
  }
  assert.equal(calls.length,8);
  const account=randomUUID();
  const stable=gearOwner({battleNetAccessToken:actor,farmAccount:account});
  const saveFarm=(key,n)=>saveReplay(key,{source:"farm",spec:policy.spec,engine,characterSlug:"fixture",
    fingerprint:auctionGearProfileFingerprint(snapshot),equipment:{marker:n},changes:[{slot:"neck",itemId:n}],
    encounter:{scenario:"single-target",fightLengthSeconds:120,targets:1,combatPolicy:n===2?policy:undefined}});
  const old=saveFarm(stable,1);
  const renewed={battleNetAccessToken:randomUUID(),farmAccount:account};
  const fresh=saveFarm(gearOwner(renewed),2);
  const repeat=(session,ids=[old,fresh])=>{
    state.session=session;
    return POST(new Request("http://localhost/api/wow/gear-replay",{method:"POST",body:JSON.stringify(ids)}));
  };
  assert.equal((await repeat({farmAccount:account})).status,401);
  assert.equal((await repeat({...renewed,farmAccount:randomUUID()})).status,409);
  assert.equal((await repeat({battleNetAccessToken:renewed.battleNetAccessToken})).status,409);
  assert.equal((await repeat(renewed,[saveFarm(owner,1),fresh])).status,409);
  assert.equal(calls.length,8);
  holdNext=true;
  const running=repeat(renewed);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal((await repeat({...renewed,battleNetAccessToken:randomUUID()})).status,429);
  release();
  const afterLogin=await running;
  assert.equal(afterLogin.status,200);
  assert.deepEqual((await afterLogin.json()).rows.map(r=>r.dps),[[1,2],[101,102]]);
  // An unexpired token-scoped receipt from before the migration is still usable in that session.
  assert.equal((await repeat({battleNetAccessToken:actor,farmAccount:account},[saveFarm(owner,1),fresh])).status,200);
  assert.equal(calls.length,16);
  const now=Date.now;
  try {
    const future=now()+3600001;
    Date.now=()=>future;
    assert.equal((await repeat(renewed)).status,409);
    assert.equal(calls.length,16);
  } finally {Date.now=now;}
  console.log("Auction and farm replay, renewed login, isolation, expiry, snapshots and concurrency passed");
}finally{
  globalThis.fetch=original;
  hooks.deregister();
  delete globalThis.__gearReplay;
  rmSync(dir,{recursive:true,force:true});
}
