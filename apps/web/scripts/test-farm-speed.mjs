import assert from "node:assert/strict";
import {setTimeout as delay} from "node:timers/promises";
import {sourcePool} from "../lib/wow/gearFarm/sourcePool.ts";

for(const users of [1,5,10,20]){
  let loads=0,active=0,peak=0;
  const pool=sourcePool(async key=>{
    loads++; peak=Math.max(peak,++active);
    await delay(4); active--;
    return {key,items:[1]};
  },()=>true);
  const clients=Array.from({length:users},()=>new AbortController());
  const started=performance.now();
  const results=await Promise.all(clients.map(c=>Promise.all(
    Array.from({length:9},(_,i)=>pool(String(i),c.signal)))));
  results[0][0].items.pop();
  assert.deepEqual((await pool("0",clients[0].signal)).items,[1]);
  if(users>1)assert.deepEqual(results[1][0].items,[1]);
  assert.equal(peak,3);
  assert.equal(loads,9);
  console.log({users,loads,peak,ms:Math.round(performance.now()-started)});
}
const cancel=new AbortController(),live=new AbortController();
let attempts=0;
const pool=sourcePool(async key=>{
  attempts++;
  if(key==="error")throw Error("unavailable");
  await delay(5);
  return {key};
},v=>v.key!=="partial",1,15);
const first=pool("en",cancel.signal),second=pool("en",live.signal);
cancel.abort();
await assert.rejects(first,{name:"AbortError"});
assert.equal((await second).key,"en");
assert.equal(attempts,1);
for(let i=0;i<2;i++){
  await assert.rejects(pool("error",live.signal),/unavailable/);
  await pool("partial",live.signal);
}
await delay(20);
await pool("en",live.signal);
assert.equal(attempts,6);
console.log("PASS isolated public reads, cancellation, retry and expiry");
import {boundedMap} from "../lib/wow/gear/boundedMap.ts";
const order=[];
assert.deepEqual(await boundedMap([0,1,2],2,live.signal,async i=>{
  await delay(i===0?30:1);order.push(i);return i;
}),[0,1,2]);
assert.deepEqual(order,[1,2,0]);
const runs=[];
await assert.rejects(boundedMap([1,2,3],2,live.signal,async i=>{
  if(i===1)throw Error("stop");
  await delay(2);runs.push(i);
}),/stop/);
assert.deepEqual(runs,[2]);
await assert.rejects(boundedMap([1,2],2,cancel.signal,async i=>i),{name:"AbortError"});
console.log("PASS rolling lanes, stable output order, failure drain and abort");

let reads=0;
const recovering=sourcePool(async key=>{
  if(++reads===1) throw new DOMException("catalog","TimeoutError");
  return key;
},()=>true);
assert.deepEqual(await Promise.all(Array.from({length:20},()=>recovering("boss",live.signal))),Array(20).fill("boss"));
assert.equal(reads,2);
const down=sourcePool(async()=>{reads++;throw Error("game catalog is temporarily unavailable");},()=>true);
await assert.rejects(down("instance",live.signal),/temporarily unavailable/);
assert.equal(reads,4);

const {marketPages}=await import("../lib/wow/gearFarm/marketPages.ts");
const pages=marketPages();
const page={limited:true,options:[{target:{itemId:5}}]};
pages.save("account1-snapshot1-depth0",page,10);
page.options[0].target.deltaDps=100;
pages.read("account1-snapshot1-depth0",20).options.length=0;
assert.deepEqual(pages.read("account1-snapshot1-depth0",20),{limited:true,options:[{target:{itemId:5}}]});
for(const key of ["account2-snapshot1-depth0","account1-snapshot2-depth0","account1-snapshot1-depth1"])assert.equal(pages.read(key,20),undefined);
assert.equal(pages.read("account1-snapshot1-depth0",120010),undefined);
