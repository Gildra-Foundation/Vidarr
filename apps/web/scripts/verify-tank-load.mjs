import {readFileSync,writeFileSync} from "node:fs";
import {measureTanks} from "../lib/wow/gearFarm/tank.ts";
import {routeTarget} from "../lib/wow/gearFarm/itinerary.ts";
import {compareTankDamage} from "../lib/wow/gearFarm/tankComparison.ts";
import {rankRoleTargets} from "../lib/wow/gearFarm/role.ts";
import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
// Allow only a local benchmark copy or the running development worker.
const [inputs,output,name]=process.argv.slice(2);
assert(inputs&&output&&["all268","all581"].includes(name));
const endpoint=new URL(process.env.ROTATION_WORKER_URL);
if(endpoint.hostname!=="127.0.0.1"){
  const ip=execFileSync("docker",["inspect","-f","{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
    "wowarcana-dev-simulation-1"],{encoding:"utf8"}).trim();
  assert(ip);
  assert.equal(endpoint.href,"http://"+ip+":8080/");
}
assert.equal(endpoint.protocol,"http:");
assert(endpoint.port&&endpoint.pathname==="/"&&!endpoint.username&&!endpoint.password);
const {options,armory,loadout,spec}=JSON.parse(readFileSync(inputs+"/"+name+"-input.json"));
assert.equal("all"+armory.activeSpecializationId,name);
const start=Date.now(); let active=0,peak=0; const times=[],responses={};
const original=globalThis.fetch;
globalThis.fetch=async (url,init)=>{
 const begin=Date.now();
 peak=Math.max(peak,++active);
 try{
  const res=await original(url,init);
  if(url.endsWith("/healthz"))console.log("capacity",res.headers.get("x-gildra-simulation-concurrency"));
  else{responses[res.status]=(responses[res.status]??0)+1;times.push(Date.now()-begin);}
  return res;
 }finally{active--;}
};
const progress=[];
const {executions,cacheHits}=await measureTanks(options,armory,loadout,spec,AbortSignal.timeout(600000),p=>{
  progress.push(p);
  if(p.completed%7===0)console.log(p.completed,p.total,Date.now()-start,peak,JSON.stringify(responses));
});
const rows=options.map(o=>o.target).filter(t=>t.roleGain).sort(rankRoleTargets).map(t=>({
 itemId:t.itemId,slot:t.slotType,percent:t.roleGain.model?.percent,gain:t.roleGain.gain,
 eligible:routeTarget(t),tank:t.tank,comparisons:t.tank?.map(compareTankDamage)
}));
assert.equal(progress.length,executions+1);
assert(progress.every((p,i)=>p.completed===i&&p.total>=p.completed));
const metrics={elapsedMs:Date.now()-start,peak,executions,cacheHits,responses,times};
writeFileSync(output+"/"+name+"-bench.json",JSON.stringify({spec:armory.activeSpecializationId,...metrics,rows},null,2)+"\n");
assert.equal(peak,2);assert.equal(active,0);assert.equal(responses[201],executions);
assert(rows.every(r=>!r.tank||r.tank.length===3||
  (r.tank.length===2&&!r.eligible&&r.comparisons.some(c=>["higher","deaths"].includes(c.kind)))));
console.log("PASS",executions,rows.filter(r=>r.eligible).length,metrics.elapsedMs);
