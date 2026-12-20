/** Single-worker control. Feed only a private, already prepared market.
 * Traces contain request digests and precise scores. Never commit them. */
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {existsSync,readFileSync,writeFileSync} from "node:fs";
import {resolve} from "node:path";
import {pathToFileURL} from "node:url";
const [root,fixture,file,mode="full",repeats="1"]=process.argv.slice(2);
const worker=process.env.GEAR_TEST_WORKER;
if(worker){
  assert.match(worker,/^http:\/\/127\.0\.0\.1:[0-9]+$/);
  assert(!existsSync(file),"Use a new private trace");
}
const load=name=>import(pathToFileURL(resolve(root,"apps/web/lib/wow/"+name+".ts")));
const {assembleAuctionGear}=await load("auctionGearPlanner");
const {prepareGearLoadout,nativeGearSimulationMeasurement}=await load("gearSimulation");
const input=JSON.parse(readFileSync(fixture,"utf8"));
const empty=process.env.GEAR_TEST_VACANT==="1";
if(empty){
  assert.equal(input.selectedSlots.length,1);
  const slot=input.selectedSlots[0];
  const before=input.loadout.length;
  input.loadout=input.loadout.filter(o=>o.slotType!==slot);
  input.equipment.equipped_items=input.equipment.equipped_items.filter(o=>o.slot.type!==slot);
  assert.equal(input.loadout.length,before-1);
}
const epoch=Date.parse(input.market.sourceUpdatedAt)+30000;
assert(Number.isFinite(epoch));
Date.now=()=>epoch;
const digest=value=>createHash("sha256").update(JSON.stringify(value)).digest("hex");
const saved=worker?undefined:JSON.parse(readFileSync(file,"utf8"));
const signal=new AbortController().signal;
const weights=process.env.GEAR_TEST_WEIGHTS;
const owner=digest("private-retail-calibration-control");
const headers={"content-type":"application/json","x-gildra-auction-search":"1"};
if(weights)assert(worker && ["cold","warm"].includes(weights));
async function prepare(){
  const {warmNativeBaseline}=await load("auctionGearWarmup");
  const t=performance.now();
  assert(await warmNativeBaseline(worker,owner,input.spec,input.encounter,input,signal),"Worker could not prepare the baseline");
  return performance.now()-t;
}
async function trial(){
  const records=[];
  let transport=0,hash=0,fights=0,reused=0,probes=0;
  const preparationMs=weights==="warm"?await prepare():0;
  // Both live and replay use the same serial worker. A quick screen submits
  // a whole window concurrently, so preserve submission order on both paths.
  let pending=Promise.resolve();
  const measure=precision=>selections=>{
    const current=pending.then(()=>run(precision,selections));
    pending=current;
    return current;
  };
  const run=async(precision,selections)=>{
    const gear=prepareGearLoadout({selections,equipment:input.equipment,loadout:input.loadout,specId:input.specId});
    const body={spec:input.spec,...input.encounter,actionListMode:"native",talentLoadout:input.activeTalentLoadout,
      armory:{profile:input.profile,specializations:input.specializations,equipment:gear.equipment},
      ...(gear.changes.length?{gearChanges:gear.changes}:{}),precision};
    const t=performance.now();
    const key=digest(body);
    hash+=performance.now()-t;
    let score;
    if(worker){
      const start=performance.now();
      const calibrate=weights && !gear.changes.length && precision==="auction-candidate";
      const response=await fetch(worker+"/v1/wow/rotation/simulations",{method:"POST",
        headers:calibrate?{...headers,"x-gildra-auction-weights":"1","x-gildra-auction-owner":owner}:headers,
        body:JSON.stringify(body),signal:AbortSignal.timeout(210000)});
      const dto=await response.json();
      if(!response.ok) throw Error("worker HTTP "+response.status+" at "+records.length+" "+String(dto.code??dto.error?.code??"").slice(0,64));
      score=nativeGearSimulationMeasurement(dto);
      if(calibrate){
        assert(score.auctionWeightsV1 && !probes,"missing or duplicate baseline calibration");
        probes=input.encounter.targets>1 || input.encounter.fightLengthSeconds>120 ? 17*32 : 16*100;
        const hit=response.headers.get("x-gildra-auction-reused")==="1";
        assert.equal(hit,weights==="warm");
        if(hit)reused=probes+score.iterations;
      }
      transport+=performance.now()-start;
    }else{
      const answer=saved.records[records.length];
      assert.equal(answer?.key,key,"SimC request "+records.length);
      score=answer.score;
    }
    fights+=score.iterations;
    records.push({key,score});
    if(worker && records.length%10===0) console.error("measured",records.length,fights);
    return score;
  };
  const t=performance.now();
  let step,turns=0;
  do{
    step=await assembleAuctionGear({...input,searchId:"private-recording",signal,objective:"dps",maxNewSimulations:32,
      checkpoint:step?.checkpoint,simulate:measure("auction-candidate"),
      ...(mode==="full"?{recheckEquipment:measure("auction-finalist")}:{quickProbe:measure("auction-quick-32")})});
    assert(++turns<1000);
  }while(mode==="full" ? !step.result.exhaustiveComplete : !step.checkpoint.exhausted);
  const elapsed=performance.now()-t;
  if(weights)assert(probes>0,"planner did not request the baseline");
  const r=step.result;
  const winners=digest([r.bestDpsConfirmed,r.bestValueConfirmed,r.bestConfirmed,r.purchases,r.spentCopper,r.comparison]);
  if(worker)writeFileSync(file,JSON.stringify({records,winners}),{flag:"wx",mode:0o600});
  else{assert.equal(records.length,saved.records.length);assert.equal(winners,saved.winners)}
  return {offers:input.options.length,empty,mode,turns,calls:records.length,fights,winners,
    ...(weights?{probes,reused,preparationMs,afterClick:fights+probes-reused}:{}),
    confirmed:[!!r.bestDpsConfirmed,!!r.bestValueConfirmed],elapsed,transport,hash,search:elapsed-transport-hash};
}
const rows=[];
for(let i=worker?0:-2;i<(worker?1:Number(repeats));i++){
  if(globalThis.gearTraffic)globalThis.gearTraffic={};
  const row=await trial();
  if(i>=0)rows.push({...row,...(globalThis.gearTraffic?{traffic:globalThis.gearTraffic}:{})});
}
const report={...rows[0],trials:rows.length};
for(const key of ["elapsed","transport","hash","search"]) report[key]=+rows.map(row=>row[key]).sort((a,b)=>a-b)[Math.floor(rows.length/2)].toFixed(3);
if(report.traffic){
  const median=values=>+values.sort((a,b)=>a-b)[Math.floor(values.length/2)].toFixed(3);
  const fields=["calls","input","output","reuse","wall","wasm"];
  const ops=new Set(rows.flatMap(r=>Object.keys(r.traffic)));
  const stats=op=>Object.fromEntries(fields.map(field=>[field,median(rows.map(r=>op?
    r.traffic[op]?.[field]??0:Object.values(r.traffic).reduce((sum,item)=>sum+item[field],0)))]));
  report.traffic={total:stats(),operations:Object.fromEntries([...ops].map(op=>[op,stats(op)]))};
}
console.log(JSON.stringify(report));
