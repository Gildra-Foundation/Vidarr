import {compareInputs,digest,repeatedDrops} from "./verify-tank-reuse.mjs";
import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { setTimeout as sleep } from "node:timers/promises";
import { AsyncLocalStorage } from "node:async_hooks";
import {execFileSync} from "node:child_process";
import {join} from "node:path";
import {battleNetAppToken} from "../lib/wow/playerProfile.ts";
import {registerHooks} from "node:module";
import {createGearFarmJobStore} from "../lib/wow/gearFarm/jobs.ts";
import {routeTarget} from "../lib/wow/gearFarm/itinerary.ts";
import {compareTankDamage} from "../lib/wow/gearFarm/tankComparison.ts";

// Only allow the running development API and simulation containers.
// No account tokens, owner identifiers or armory documents are exported.
const [inputs,target,group="four",controls]=process.argv.slice(2);
assert(inputs && target && ["four","pair"].includes(group));
for(const [service,key] of [["simulation","ROTATION_WORKER_URL"],["api","API_INTERNAL_URL"]]){
  const ip=execFileSync("docker",["inspect","-f","{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
    "wowarcana-dev-"+service+"-1"],{encoding:"utf8"}).trim();
  assert(ip);
  assert.equal(process.env[key],"http://"+ip+":8080");
}
const roster=group==="pair"?[268,581]:[250,104,66,73];
const repeats=group==="pair"?repeatedDrops(controls):[];
// Blood initially had no standalone all-slot fixture. Observe the resolved
// options before measurement without storing the snapshot or modifying it.
if(group==="four"){
  globalThis.observeTankInputs=(options,armory,loadout)=>{
    if(armory.activeSpecializationId===250){
      assert.equal(repeats.length,0);
      repeats.push(...compareInputs(options,armory,loadout,[271473,271477]));
    }
  };
  registerHooks({load(url,ctx,next){
    const res=next(url,ctx);
    if(!url.endsWith("/gearFarm/tank.ts"))return res;
    const source=readFileSync(new URL(url),"utf8"),anchor="const sorted=options.filter";
    assert.equal(source.split(anchor).length,2);
    return {...res,source:source.replace(anchor,"globalThis.observeTankInputs(options,armory,loadout);"+anchor)};
  }});
}
const {runGearFarmFromSnapshot}=await import("../lib/wow/gearFarm/runner.ts");
const token=await battleNetAppToken();
const work=new AsyncLocalStorage();
const store=createGearFarmJobStore({concurrency:2});
const begin=Date.now();
let active=0,peak=0,running=0,peakSearch=0;
const network=globalThis.fetch;
globalThis.fetch=async (url,init)=>{
 const entry=work.getStore();
 const endpoint=new URL(url);
 if(!entry) return network(url,init);
 const simulation=endpoint.origin===process.env.ROTATION_WORKER_URL && endpoint.pathname==="/v1/wow/rotation/simulations";
 const kind=simulation?"fights":endpoint.origin===process.env.API_INTERNAL_URL?"catalog":endpoint.hostname.endsWith(".blizzard.com")?"blizzard":"other";
 const start=Date.now();
 if(simulation){
   peak=Math.max(peak,++active);
   const request=JSON.parse(init.body);
   const change=request.gearChanges?.[0];
   assert.equal(request.precision,"auction-finalist");
   assert.equal(request.fightLengthSeconds,120);
   assert((request.gearChanges?.length??0)<=1);
   const drop=[250,581].includes(entry.spec)&&repeats.find(r=>r.item===change?.itemId);
   if(drop){
     assert(JSON.stringify(request.armory.equipment)===JSON.stringify(drop.equipment),"Different equipped items");
     assert.equal(digest(request.gearChanges),drop.digest);
   }
   entry.attempts.push({...(drop?{digest:drop.digest}:{}),ms:start-begin,profile:init.headers["X-Gildra-Tank-Profile"],
     seed:init.headers["X-Gildra-Tank-Seed"],item:change?.itemId??0,slot:change?.slot});
 }
 let status="failed";
 try {const response=await network(url,init);status=response.status;return response;}
 finally{
  if(simulation)active--;
  entry.status[kind+"_"+status]=(entry.status[kind+"_"+status]||0)+1;
  if(simulation)entry.fights.push([start-begin,Date.now()-start,status]);
 }
};
const tasks=roster.map((spec,i)=>{
 const {character,armory}=JSON.parse(readFileSync(join(inputs,"role"+spec+".json")));
 assert.equal(armory.activeSpecializationId,spec);
 const input={characterSlug:"eu--public--qa",locale:"ru",mode:"full",dungeonDifficulty:"mythic-plus",mythicKeyLevel:10,raidDifficulty:"heroic"};
 const owner="q"+i;
 const record={spec,created:Date.now()-begin,progress:[],fights:[],attempts:[],status:{}};
 const job=store.enqueue(owner,(signal,send,reserve)=>work.run(record,async()=>{
  const enter=async()=>{
    record.requested=Date.now()-begin;
    await reserve();
    record.start=Date.now()-begin;
    peakSearch=Math.max(peakSearch,++running);
    console.log("START",spec,record.start,record.start-record.created);
  };
  try{
   return await runGearFarmFromSnapshot(input,character,armory,token,signal,p=>{
    send(p);
    if(p.phase!==record.progress.at(-1)?.phase||p.completed!==record.progress.at(-1)?.completed)
      record.progress.push({ms:Date.now()-begin,phase:p.phase,completed:p.completed,total:p.total});
   },undefined,undefined,enter);
  }finally{record.end=Date.now()-begin;if(record.start!==undefined)running--;}
 }));
 record.initial=job.status;record.position=job.queuePosition;
 assert.equal(store.get("other",job.id),null);
 return {owner,id:job.id,record};
});
function save(){
 writeFileSync(target+".json",JSON.stringify({peak,peakSearch,elapsed:Date.now()-begin,rows:tasks.map(t=>t.record)},null,2)+"\n",{mode:0o600});
}
assert.deepEqual(tasks.map(t=>t.record.initial),roster.map((_,i)=>i===0?"running":"queued"));
let last=0;
while(tasks.some(t=>!t.record.terminal)){
 await sleep(500);
 for(const {record:r,owner,id} of tasks){
  if(r.terminal)continue;
  const job=store.get(owner,id);
  assert(job);
  if(["running","queued"].includes(job.status))continue;
  r.terminal=job.status;r.error=job.error;r.observed=Date.now()-begin;
  if(job.result){
   const res=job.result;
   assert.equal(res.character.specId,r.spec);assert.equal(res.role,"tank");
   r.coverage=res.coverage;
   r.targets=res.activities.flatMap(a=>a.targets.filter(t=>t.tank).map(t=>({
     activity:a.id,encounter:t.encounterId,token:t.tokenId,item:t.itemId,slot:t.slotType,eligible:routeTarget(t),tank:t.tank,comparisons:t.tank.map(compareTankDamage),
     gain:t.roleGain.gain,before:t.roleGain.model?.before,after:t.roleGain.model?.after,percent:t.roleGain.model?.percent
   })));
  }
  console.log("END",r.spec,job.status,r.error,r.observed,r.fights.length,r.targets?.length);
  save();
 }
 if(Date.now()-last>30000){save();last=Date.now();console.log("TICK",last-begin,tasks.map(t=>t.record.fights.length).join(","));}
}
save();
assert.equal(peakSearch,1);assert.equal(running,0);
assert.equal(peak,2);assert.equal(active,0);
for(const {record} of tasks){
 assert.equal(record.status.fights_201,record.coverage?.executions);
 if([250,581].includes(record.spec)){
   const blood=record.spec===250;
   assert.equal(repeats.length,2);
   assert.equal(record.coverage.cacheHits,blood?4:14);
   assert.equal(record.coverage.executions,blood?124:180);
   for(const drop of repeats){
     const rows=record.targets.filter(t=>t.item===drop.item);
     assert.deepEqual(rows.map(t=>[t.activity,t.encounter,t.token]).sort(),drop.sources);
     assert.deepEqual(rows[0].tank,rows[1].tank);
     assert.equal(record.attempts.filter(a=>a.digest===drop.digest).length,blood?2:7);
   }
 }
 assert.equal(record.status.fights_201,record.attempts.length);
 assert(record.end-record.start<600000);
}
assert(tasks.every(t=>t.record.terminal==="completed"&&t.record.fights.length>0&&t.record.targets?.length));
console.log("PASS");
