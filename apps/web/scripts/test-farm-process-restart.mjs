import assert from "node:assert/strict";
import {spawnSync} from "node:child_process";
import {randomUUID} from "node:crypto";
import {mkdtempSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {fileURLToPath} from "node:url";
import {createGearFarmJobStore} from "../lib/wow/gearFarm/jobs.ts";
import {parseFarmScope} from "../lib/wow/gearFarm/recovery.ts";

const scope=parseFarmScope({characterSlug:"synthetic",profileKey:"v1",locale:"en",selectedSlots:["WRIST"]});
const store=createGearFarmJobStore();
if(process.argv[2]==="child"){
  for(const owner of ["active","queued","cancelId","cancelRequest","expired"]){
    const job=store.enqueue(owner,()=>new Promise(()=>{}),{scope,clientRequestId:Date.now()+":"+randomUUID()});
    process.stdout.write(JSON.stringify({owner,...job})+"\n");
  }
  process.kill(process.pid,"SIGKILL");
}else{
  const dir=mkdtempSync(join(tmpdir(),"farm-restart-"));
  process.env.GILDRA_AUCTION_STATE_DIR=dir;
  process.env.AUTH_SECRET=randomUUID();
  try{
    const child=spawnSync(process.execPath,[...process.execArgv,fileURLToPath(import.meta.url),"child"],{encoding:"utf8"});
    assert.equal(child.signal,"SIGKILL",child.stderr);
    const jobs=Object.fromEntries(child.stdout.trim().split("\n").map(line=>{const job=JSON.parse(line);return [job.owner,job];}));
    assert.equal(jobs.active.status,"running");
    assert.equal(jobs.queued.status,"queued");
    let runs=0;
    const run=async()=>{runs++;return {activities:[],coverage:{}};};
    assert.equal(store.recover("other",scope,run,jobs.active.id),null);
    assert.equal(store.recover("active",{...scope,locale:"ru"},run),null);
    assert.equal(store.recover("active",scope,run,jobs.queued.id),null);
    assert.equal(store.cancel("cancelId",jobs.cancelId.id,scope).status,"cancelled");
    assert.equal(store.cancelRequest("cancelRequest",{scope,clientRequestId:jobs.cancelRequest.clientRequestId}).status,"cancelled");
    for(const owner of ["cancelId","cancelRequest"])assert.equal(createGearFarmJobStore().recover(owner,scope,run),null);
    assert.equal(createGearFarmJobStore({now:()=>Date.now()+1801000}).recover("expired",scope,run),null);
    assert.equal(store.recover("active",scope,run,jobs.active.id).id,jobs.active.id);
    assert.equal(store.recover("queued",scope,run,undefined,jobs.queued.clientRequestId).id,jobs.queued.id);
    assert.equal(store.recover("active",scope,run),null);
    await new Promise(resolve=>setImmediate(resolve));
    const restored=createGearFarmJobStore();
    for(const owner of ["active","queued"]){
      assert.equal(restored.get(owner,jobs[owner].id,scope).status,"completed");
      assert.equal(restored.recover(owner,scope,run),null);
    }
    assert.equal(runs,2);
    console.log("PASS process kill, active and queued recovery, identity, expiry, cancellation and ownership");
  }finally{rmSync(dir,{recursive:true,force:true});}
}
