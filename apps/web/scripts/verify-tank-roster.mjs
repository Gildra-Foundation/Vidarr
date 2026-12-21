// Inputs are private, locally retained snapshots. Only measurements and loot IDs leave this process.
import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {measureTanks} from "../lib/wow/gearFarm/tank.ts";
import {compareTankDamage} from "../lib/wow/gearFarm/tankComparison.ts";
import {dungeonPriority,routeTarget} from "../lib/wow/gearFarm/itinerary.ts";

const [inputs,out,mode,...ids]=process.argv.slice(2);
assert(["serial","parallel"].includes(mode)&&ids.length);
const load=name=>JSON.parse(readFileSync(join(inputs,name+".json")));
if(mode==="parallel"){
  const ip=execFileSync("docker",["inspect","-f","{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
    "wowarcana-dev-simulation-1"],{encoding:"utf8"}).trim();
  assert(ip);
  assert.equal(new URL(process.env.ROTATION_WORKER_URL).href,"http://"+ip+":8080/");
}

for(const spec of ids.map(Number)){
  assert([66,73,104,250].includes(spec));
  const {options,armory,loadout,spec:slug}=load("base"+spec+"-input");
  const baseline=load("base"+spec);
  assert.equal(armory.activeSpecializationId,spec);
  assert.equal(baseline.role,"tank");
  assert.deepEqual(baseline.settings.selectedSlots,["NECK","WRIST","FEET"]);
  const elapsed=Date.now();
  let active=0,peak=0,success=0;
  const original=globalThis.fetch;
  if(mode==="parallel"){
    globalThis.fetch=async (url,init)=>{
      if(url.endsWith("/healthz"))return original(url,init);
      peak=Math.max(peak,++active);
      try{
        const res=await original(url,init);
        if(res.status===201)success++;
        return res;
      }finally{active--;}
    };
    try{
      const events=[];
      const {executions:n,cacheHits}=await measureTanks(options,armory,loadout,slug,AbortSignal.timeout(600000),p=>events.push(p));
      assert.equal(peak,2);
      assert.equal(active,0);
      assert.equal(n,success);
      assert.equal(cacheHits,0);
      assert.equal(n,baseline.coverage.executions);
      assert.deepEqual(events.at(-1),{phase:"simulating",completed:n,total:n});
      assert(events.every((p,i)=>p.completed===i&&p.total>=p.completed));
    }finally{globalThis.fetch=original;}
  }
  const rows=[];
  for(const a of baseline.activities){
    for(const t of a.targets.filter(t=>t.roleGain)){
      const matches=options.filter(o=>o.activityId===a.id&&o.target.itemId===t.itemId&&o.target.slotType===t.slotType);
      assert.equal(matches.length,1);
      const measured=matches[0].target;
      assert.deepEqual(measured.roleGain,t.roleGain);
      if(mode==="parallel")assert.deepEqual(measured.tank,t.tank);
      assert.equal(t.verification,"variant_verified");
      assert.equal(a.access,"level_condition_met");
      rows.push({item:t.itemId,slot:t.slotType,group:a.group,source:a.id,level:t.itemLevel,
        gain:t.roleGain.gain,...t.roleGain.model,tank:t.tank,eligible:routeTarget(t),
        comparisons:t.tank?.map(compareTankDamage)});
    }
  }
  assert.equal(rows.length,options.filter(o=>o.target.roleGain).length);
  assert.equal(new Set(rows.map(r=>r.item)).size,rows.length);
  const priority=dungeonPriority(baseline.activities).map(p=>({id:p.activity.id,count:p.count,gain:p.gain}));
  const output={spec,executions:baseline.coverage.executions,limited:baseline.coverage.searchLimited,rows,priority};
  writeFileSync(join(out,mode+spec+".json"),JSON.stringify(output,null,2)+"\n");
  console.log("PASS",spec,mode,output.executions,rows.filter(r=>r.eligible).map(r=>r.item),Date.now()-elapsed);
}
