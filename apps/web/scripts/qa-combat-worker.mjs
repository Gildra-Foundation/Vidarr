// Local replay only. Never log the account snapshot or put it in source control.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {replayUncertainty} from "../lib/wow/gear/replayUncertainty.ts";
import {parseCombatPolicy} from "../lib/wow/gear/combatPolicy.ts";
const url=new URL("/v1/wow/rotation/simulations",process.env.ROTATION_WORKER_URL??"http://127.0.0.1:58197");
assert(["localhost","127.0.0.1"].includes(url.hostname));
const {spec,armory,talentLoadout}=JSON.parse(readFileSync(process.env.GILDRA_WEIGHTS_ARMORY));
assert.equal(spec,"fury-warrior");
const timing=process.argv.includes("--timing");
const common={spec,armory,talentLoadout,scenario:"single-target",fightLengthSeconds:timing?30:120,targets:1,precision:"auction-candidate"};
const originalPolicy=parseCombatPolicy({version:1,spec,edition:"retail",mode:"priority",trinkets:false,consumables:false,buffs:[],
  rules:["bloodthirst","raging-blow"].map(ability=>({ability,conditions:[]}))},"retail");
// The optional timing comparison holds every action and queue delay fixed.
const control=timing?{...common,actionListMode:"gear-policy",combatPolicy:
  parseCombatPolicy({...originalPolicy,queueLagMs:150},"retail")}:{...common,actionListMode:"native"};
const combatPolicy=timing?parseCombatPolicy({...control.combatPolicy,invulnerableSeconds:6},"retail"):originalPolicy;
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
  const expected={"auction-quick-32":32,"auction-candidate":100,"auction-finalist":750};
  for(const sample of data.results??[data]){
    assert.equal(sample.iterations,expected[input.base?.precision??input.precision]);
    assert.ok(Number.isFinite(sample.dpsError)&&sample.dpsError>=0);
  }
  console.log(input.base?.precision??input.precision,input.base?.actionListMode??input.actionListMode,Math.round(performance.now()-before)+"ms",
    (data.results??[data]).map(x=>[x.iterations,x.dpsMean,x.dpsError]));
  return data;
}
if(process.argv.includes("--selection")){
  assert.ok(!timing,"Use the 120s fixture for the precision reversal");
  const {verifySelection}=await import("./qa-combat-selection.mjs");
  await verifySelection({base,candidates,run});
}else await compare();

async function compare(){
  const reference=await run(control,true);
  const custom=await run(base,true);
  assert.notEqual(reference.dpsMean,custom.dpsMean);
  assert.notDeepEqual(reference.auctionWeightsV1,custom.auctionWeightsV1);
  if(timing){
    const check=await run(control);
    assert.equal(check.dpsMean,reference.dpsMean);
    assert.ok(custom.dpsMean<reference.dpsMean);
    assert.notDeepEqual(reference.auctionWeightsV1.slopes,custom.auctionWeightsV1.slopes);
    console.log("Haste slopes without and with immunity",reference.auctionWeightsV1.slopes.haste_rating,custom.auctionWeightsV1.slopes.haste_rating);
  }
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
  for(const profile of [control,base]){
    const batch=await run({base:{...profile,precision},candidates});
    const means=batch.results.map(x=>x.dpsMean);
    assert.equal(means.length,2);
    assert.ok(means.every(n=>Number.isFinite(n)&&n>0));
    rows.push({dps:means,errors:batch.results.map(x=>x.dpsError),delta:means[1]-means[0]});
  }
  assert.notEqual(rows[0].delta,rows[1].delta);
  console.log(timing?"B minus A DPS, without and with immunity":"B minus A DPS, standard and custom",rows.map(r=>r.delta));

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
      source:"auction",characterSlug:"fixture",spec,engine:reference.engine,fingerprint,equipment:armory.equipment,
      changes:gearChanges,encounter:{scenario:"single-target",fightLengthSeconds:common.fightLengthSeconds,targets:1,...(i?{combatPolicy}:control.combatPolicy?{combatPolicy:control.combatPolicy}:{})},
    }));
    const ids=receipts.map(row=>saveReplay("owner",row));
    assert.throws(()=>readReplays("different",ids));
    assert.throws(()=>readReplays("owner",[ids[0],ids[0]]));
    assert.throws(()=>readReplays("owner",[ids[0],saveReplay("owner",{...receipts[1],fingerprint:"changed"})]));
    const pair=readReplays("owner",ids);
    const signal=AbortSignal.timeout(90000);
    await assert.rejects(replayRotations(pair,{...snapshot,activeTalentLoadout:"changed"},signal),/snapshot_changed/);
    const result=await replayRotations(pair,snapshot,signal);
    assert.equal(result.iterations,750);
    assert.deepEqual(result.rows,rows);
    const bounds=result.rows.map(replayUncertainty);
    assert.ok(bounds.every(item=>item&&Number.isFinite(item.margin)&&!item.paired));
    console.log("Encrypted replay verified",bounds);
  }finally{rmSync(dir,{recursive:true,force:true});}
}
