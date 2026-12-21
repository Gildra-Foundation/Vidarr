import {createGearFarmJobStore} from "../lib/wow/gearFarm/jobs.ts";
import assert from "node:assert/strict";
import {setTimeout as delay} from "node:timers/promises";
for (const concurrency of [1,2]) {
  const store=createGearFarmJobStore({concurrency});
  const started=performance.now(),order=[];
  let active=0, peak=0;
  const ids=Array.from({length:8},(_,n)=>store.enqueue("user"+n,async()=>{
    order.push(n);
    peak=Math.max(peak,++active);
    await delay(50);active--;
    return {activities:[],coverage:{}};
  }).id);
  assert.throws(()=>store.enqueue("user0",async()=>({})),/already_running/);
  const extra=Array.from({length:concurrency},(_,n)=>store.enqueue("extra"+n,async()=>({})).id);
  assert.throws(()=>store.enqueue("overflow",async()=>({})),/queue_full/);
  extra.forEach((id,n)=>store.cancel("extra"+n,id));
  while (ids.some((id,n)=>store.get("user"+n,id)?.status!=="completed")) {
    if(performance.now()-started>5000)throw Error("stalled");await delay(5);
  }
  assert.equal(peak,concurrency);assert.deepEqual(order,[0,1,2,3,4,5,6,7]);
  console.log("QUEUE",JSON.stringify({concurrency,peak,tasks:ids.length,ms:Math.round(performance.now()-started),overflow:"rejected",cancelled:extra.length}));
}
