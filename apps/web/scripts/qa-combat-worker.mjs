// Local replay only. Never log the account snapshot or put it in source control.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {parseCombatPolicy} from "../lib/wow/gear/combatPolicy.ts";
const url=new URL("/v1/wow/rotation/simulations",process.env.ROTATION_WORKER_URL??"http://127.0.0.1:58197");
assert(["localhost","127.0.0.1"].includes(url.hostname));
const {spec,armory,talentLoadout}=JSON.parse(readFileSync(process.env.GILDRA_WEIGHTS_ARMORY));
assert.equal(spec,"fury-warrior");
const common={spec,armory,talentLoadout,scenario:"single-target",fightLengthSeconds:120,targets:1,precision:"auction-candidate"};
const combatPolicy=parseCombatPolicy({version:1,spec,edition:"retail",mode:"priority",trinkets:false,consumables:false,buffs:[],
  rules:["bloodthirst","raging-blow"].map(ability=>({ability,conditions:[]}))},"retail");
const base={...common,combatPolicy,actionListMode:"gear-policy"};
const candidates=[[240918,240892],[240914,240906]].map(gemIds=>({gearChanges:[{slot:"neck",itemId:268265,bonusIds:[13335,13848,13987],gemIds}]}));
async function run(input,calibrate=false){
  const before=performance.now();
  const response=await fetch(url.href+(input.candidates?"/batch":""),{method:"POST",redirect:"error",signal:AbortSignal.timeout(180000),
    headers:{"Content-Type":"application/json","X-Gildra-Auction-Search":"1",...(calibrate?{"X-Gildra-Auction-Weights":"1","X-Gildra-Auction-Owner":"a".repeat(64)}:{})},
    body:JSON.stringify(input)});
  assert.equal(response.ok,true,"HTTP "+response.status+(response.ok?"":" "+(await response.json()).code));
  const data=await response.json();
  if(calibrate)assert.ok(data.auctionWeightsV1);
  console.log(input.base?.precision??input.precision,input.base?.actionListMode??input.actionListMode,Math.round(performance.now()-before)+"ms",
    (data.results??[data]).map(x=>[x.iterations,x.dpsMean,x.dpsError]));
  return data;
}
const standard=await run({...common,actionListMode:"native"},true);
const custom=await run(base,true);
assert.notEqual(standard.dpsMean,custom.dpsMean);
assert.notDeepEqual(standard.auctionWeightsV1,custom.auctionWeightsV1);
for(const precision of ["auction-quick-32","auction-candidate","auction-finalist"]){
  const batch=await run({base:{...base,precision},candidates});
  assert.equal(batch.results.length,2);
  for(const [index,candidate] of candidates.entries()){
    const single=await run({...base,...candidate,precision});
    assert.equal(batch.results[index].iterations,single.iterations);
    assert.equal(batch.results[index].dpsMean,single.dpsMean);
  }
  assert.notEqual(batch.results[0].dpsMean,batch.results[1].dpsMean);
}

// Hold gear fixed across policies. A change in the gear delta is not a significance test.
const precision="auction-finalist";
const rows=[];
for(const profile of [{...common,actionListMode:"native"},base]){
  const batch=await run({base:{...profile,precision},candidates});
  const means=batch.results.map(x=>x.dpsMean);
  assert.equal(means.length,2);
  assert.ok(means.every(n=>Number.isFinite(n)&&n>0));
  rows.push(means[1]-means[0]);
}
assert.notEqual(rows[0],rows[1]);
console.log("B minus A DPS, standard and custom",rows);

// Exercise the exact server replay path with encrypted receipts, not user-supplied gear.
const {mkdtempSync,rmSync}=await import("node:fs");
const {tmpdir}=await import("node:os");
const {join}=await import("node:path");
const {randomUUID}=await import("node:crypto");
const {readReplays,saveReplay,replayRotations}=await import("../lib/wow/gear/rotationReplay.ts");
const {auctionGearProfileFingerprint}=await import("../lib/wow/auctionGearFingerprint.ts");
const dir=mkdtempSync(join(tmpdir(),"rotation-pair-"));
process.env.GILDRA_AUCTION_STATE_DIR=dir;
process.env.AUTH_SECRET=randomUUID();
process.env.ROTATION_WORKER_URL=url.origin;
try{
  const snapshot={...armory,activeTalentLoadout:talentLoadout};
  const fingerprint=auctionGearProfileFingerprint(snapshot);
  const receipts=candidates.map(({gearChanges},i)=>({
    source:"auction",characterSlug:"fixture",spec,engine:standard.engine,fingerprint,equipment:armory.equipment,
    changes:gearChanges,encounter:{scenario:"single-target",fightLengthSeconds:120,targets:1,...(i?{combatPolicy}:{})},
  }));
  const ids=receipts.map(row=>saveReplay("owner",row));
  assert.throws(()=>readReplays("different",ids));
  assert.throws(()=>readReplays("owner",[ids[0],ids[0]]));
  assert.throws(()=>readReplays("owner",[ids[0],saveReplay("owner",{...receipts[1],fingerprint:"changed"})]));
  const pair=readReplays("owner",ids);
  const signal=AbortSignal.timeout(90000);
  await assert.rejects(replayRotations(pair,{...snapshot,activeTalentLoadout:"changed"},signal),/snapshot_changed/);
  const result=await replayRotations(pair,snapshot,signal);
  assert.deepEqual(result.rows.map(row=>row.delta),rows);
  console.log("Encrypted replay verified",result.rows.map(row=>row.errors));
}finally{rmSync(dir,{recursive:true,force:true});}
