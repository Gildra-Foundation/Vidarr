import assert from "node:assert/strict";
import {admit,QueueFull} from "../lib/wow/gear/admit.ts";
let calls=0;
const waits=[];
const result=await admit(async()=>{
  if(++calls<4)throw new QueueFull();
  return "accepted";
},async ms=>{waits.push(ms);return true;});
assert.equal(result,"accepted");
assert.deepEqual(waits.map(ms=>Math.floor(ms/5000)),[1,2,3]);
calls=0;
assert.equal(await admit(async()=>{calls++;throw new QueueFull();},async()=>false),undefined);
assert.equal(calls,1);
for(const message of ["Search queue is full","You already have an active search","connection lost"]){
  const error=new Error(message);
  await assert.rejects(admit(async()=>{throw error;},async()=>assert.fail()),error);
}
