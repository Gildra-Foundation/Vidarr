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

// Full tank searches reserve both native lanes. Simulate profile loading
// before admission and account for every active millisecond across the wait.
{
  let now=0;
  const store=createGearFarmJobStore({concurrency:2,now:()=>now,deadlineMs:1000,retentionMs:5000});
  const order=[],gates=[];
  const jobs=[0,1,2,3].map(i=>store.enqueue("tank"+i,async(_,send,reserve)=>{
    if(i===1)now+=100;
    await reserve();
    order.push(i);
    return new Promise(resolve=>{gates[i]=resolve;});
  }));
  const read=i=>store.get("tank"+i,jobs[i].id);
  await delay(0);
  assert.deepEqual(order,[0]);
  assert.deepEqual(jobs.map((_,i)=>read(i).queuePosition),[undefined,1,2,3]);
  assert.equal(store.get("tank0",jobs[1].id),null);
  now=700;
  gates[0](result);
  await delay(0);
  assert.deepEqual(order,[0,1]);
  assert.equal(read(1).expiresAt,1600);
  assert.equal(read(2).queuePosition,1);
  now=1600;
  assert.equal(read(1).error,"plan_timed_out");
  await delay(0);
  assert.deepEqual(order,[0,1,2]);
  assert.equal(read(3).queuePosition,1);
  gates[1](result);
  gates[2](result);
  await delay(0);
  gates[3](result);
  await delay(0);
  assert.deepEqual(jobs.map((_,i)=>read(i).status),["completed","failed","completed","completed"]);
}
for(const cancel of [0,1]){
  const store=createGearFarmJobStore({concurrency:2});
  const order=[];
  const jobs=[0,1,2].map(i=>store.enqueue("q"+i,async(_,send,reserve)=>{
    await reserve();
    order.push(i);
    if(i===0)return new Promise(()=>{});
    return result;
  }));
  await delay(0);
  store.cancel("q"+cancel,jobs[cancel].id);
  await delay(0);
  if(cancel===1)store.cancel("q0",jobs[0].id);
  await delay(0);
  assert.deepEqual(order,cancel===1?[0,2]:[0,1,2]);
  assert.equal(store.get("q"+cancel,jobs[cancel].id).status,"cancelled");
  assert.equal(store.get("q2",jobs[2].id).status,"completed");
}
{
  const store=createGearFarmJobStore({concurrency:2});
  const running=store.enqueue("tank",async(_,send,reserve)=>{await reserve();return new Promise(()=>{});});
  const quick=store.enqueue("quick",async()=>result);
  await delay(0);
  assert.equal(store.get("quick",quick.id).status,"completed");
  store.cancel("tank",running.id);
}
console.log("PASS full tank admission, preserved active deadlines, transfer, cancellation and short searches");

for (const age of [100,46_000]) {
  let clock=Date.now(), finish;
  const store=createGearFarmJobStore({now:()=>clock});
  store.enqueue("active",()=>new Promise(resolve=>{finish=resolve;}));
  const add=(name,mode)=>store.enqueue(name,async()=>result,{
    scope:parseFarmScope({...scope,mode,selectedSlots:["CHEST"]}),clientRequestId:clock+":"+crypto.randomUUID()});
  const large=add("large","full");
  clock+=age;
  const small=add("small","quick");
  assert.equal(small.queuePosition,age<45000?1:2);
  assert.equal(store.get("large",large.id).queuePosition,age<45000?2:1);
  finish(result);
  await delay(5);
}
