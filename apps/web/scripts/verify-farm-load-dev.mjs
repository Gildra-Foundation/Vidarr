// Feed private armory snapshots as paths. Execute in a separate Node process
// with the dev-only API and worker, never in the shared web process.
import {execFileSync} from "node:child_process";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {setTimeout as delay} from "node:timers/promises";
import {createGearFarmJobStore} from "../lib/wow/gearFarm/jobs.ts";
import {runGearFarmFromSnapshot} from "../lib/wow/gearFarm/runner.ts";

const profiles=process.argv.slice(2);
assert.equal(profiles.length,20);
for(const [variable,service] of [["API_INTERNAL_URL","api"],["ROTATION_WORKER_URL","simulation"]]){
  const ip=execFileSync("docker",["inspect","-f","{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
    "wowarcana-dev-"+service+"-1"],{encoding:"utf8"}).trim();
  assert.match(ip,/^\d+\.\d+\.\d+\.\d+$/);
  assert.equal(process.env[variable],"http://"+ip+":8080");
}
const token=process.env.FARM_DEV_TOKEN;
assert(token);
const queue=createGearFarmJobStore({concurrency:2});
const settings={characterSlug:"eu--public--qa",locale:"ru",dungeonDifficulty:"mythic-plus",
  mythicKeyLevel:10,raidDifficulty:"heroic"};
for(const batch of [5,10,20]){
  const start=Date.now();
  const results=await Promise.all(profiles.slice(0,batch).map(async (path,index)=>{
    const {character,armory}=JSON.parse(readFileSync(path,"utf8"));
    const owner="load-"+batch+"-"+index;
    let attempts=0,job,started,first;
    const task=(signal,publish,reserve)=>{
      started=Date.now();
      return runGearFarmFromSnapshot(settings,character,armory,token,signal,progress=>{
        if(progress.preview&&!first) first=Date.now();
        publish(progress);
      },undefined,undefined,reserve);
    };
    while(!job){
      try{job=queue.enqueue(owner,task);}
      catch(error){
        if(error.message!=="plan_queue_full"||++attempts>2000) throw error;
        await delay(1000);
      }
    }
    while(["queued","running"].includes(job.status)){
      await delay(500);
      job=queue.get(owner,job.id);
    }
    console.log(JSON.stringify({batch,index,ilvl:armory.profile.equipped_item_level,
      spec:armory.activeSpecializationId,state:job.status,error:job.error,attempts,
      seconds:(Date.now()-start)/1000,wait:(started-start)/1000,
      preview:first?(first-start)/1000:null,targets:job.result?.activities.flatMap(a=>a.targets).length,
      executions:job.result?.coverage.executions}));
    return job.status;
  }));
  assert(results.every(state=>state==="completed"));
}
