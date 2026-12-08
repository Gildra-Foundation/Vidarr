import assert from "node:assert/strict";
import {setTimeout as delay} from "node:timers/promises";
import {createGearFarmJobStore} from "../lib/wow/gearFarm/jobs.ts";
import {GearFarmClient} from "../lib/wow/gearFarm/client.ts";
import {parseFarmScope} from "../lib/wow/gearFarm/recovery.ts";

const scope=parseFarmScope({characterSlug:"sample",profileKey:"test",locale:"en"});
const result={activities:[],coverage:{}};
const queue=createGearFarmJobStore();
let release;
queue.enqueue("running",()=>new Promise(resolve=>{release=resolve;}));
const first=queue.enqueue("first",async()=>result);
const second=queue.enqueue("second",async()=>result);
assert.equal(first.queuePosition,1);
assert.equal(second.queuePosition,2);
queue.cancel("first",first.id);
assert.equal(queue.get("second",second.id).queuePosition,1);
release(result);
await delay(5);
assert.equal(queue.get("second",second.id).queuePosition,undefined);

const refused=()=>Response.json({error:"plan_queue_full"},{status:429,headers:{"Retry-After":"5"}});
let attempts=0, state;
const cancelled=new GearFarmClient(scope,s=>state=s,{fetch:async(_,init)=>{
  if(init.method==="POST"){attempts++;return refused();}
  return Response.json({job:null});
}});
await cancelled.recover();
const pending=cancelled.start();
await delay(5);
assert(state.waitingForSpace);
await cancelled.cancel();
await pending;
assert(!state.waitingForSpace && !state.error);
assert.equal(attempts,1);
cancelled.detach();
console.log("PASS live queue position, immediate cancellation during admission retry");

import {pickerFailure} from "../components/wow/forever/foreverPickerCopy.ts";
for (const lang of ["ru","en"]) {
  const full=pickerFailure("Search queue is full",lang);
  assert(!full.open && full.text.includes(lang==="ru"?"Повторите подбор":"Try your search"));
  const duplicate=pickerFailure("You already have an active search",lang);
  assert.equal(duplicate.open,lang==="ru"?"Открыть текущий подбор":"Open current search");
  assert.deepEqual(pickerFailure("Bad import",lang),{text:"Bad import"});
}
console.log("PASS distinguish capacity, active search and unrelated errors in RU/EN");
