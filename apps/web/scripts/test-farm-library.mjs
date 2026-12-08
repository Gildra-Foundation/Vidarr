import assert from "node:assert/strict";
import {mkdtempSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {randomUUID} from "node:crypto";
import {farmLibrary} from "../lib/wow/gearFarm/library.ts";
import {GearFarmClient} from "../lib/wow/gearFarm/client.ts";
import {parseFarmScope} from "../lib/wow/gearFarm/recovery.ts";
const dir=mkdtempSync(tmpdir()+"/farm-");
process.env.GILDRA_AUCTION_STATE_DIR=dir;
process.env.AUTH_SECRET=randomUUID();
const scope=parseFarmScope({characterSlug:"sample",profileKey:"v1",locale:"ru",hero:20});
const job={scope,id:"job",createdAt:Date.now(),expiresAt:Date.now()+60000,clientRequestId:Date.now()+":"+randomUUID(),status:"completed",result:{activities:[],coverage:{},alternatives:{fast:{}}}};
try {
  const lib=farmLibrary("a",scope);
  lib.save(job," one ","fast");
  const [row]=lib.list();
  assert.equal(row.label,"one");
  assert.equal(row.choice,"fast");
  assert(!("job" in row));
  assert.deepEqual(lib.get(row.id),{...job,expiresAt:job.createdAt+7*86400000});
  assert.equal(farmLibrary("b",scope).remove(row.id),false);
  assert.equal(farmLibrary("a",{...scope,hero:21}).get(row.id),undefined);
  assert.equal(farmLibrary("a",{...scope,profileKey:"v2"}).list().length,0);
  assert.throws(()=>lib.save({...job,status:"queued"},"queued"));
  assert.throws(()=>lib.save(job,"wrong","other"));
  for(let n=2;n<=6;n++)lib.save(job,"set"+n);
  assert.throws(()=>lib.save(job,"extra"),/library_full/);
  assert(lib.remove(row.id));
  assert.equal(lib.list().length,5);
  assert(!lib.get(row.id));
  const calls=[];
  let state;
  const client=new GearFarmClient(scope,s=>state=s,{fetch:async(url,init)=>{
    calls.push(url);
    if(init.method==="POST")return Response.json({...job,clientRequestId:JSON.parse(init.body).clientRequestId});
    return Response.json({refreshRequired:true});
  }});
  try {
    await client.recover(row.id);
    assert(calls[0].includes("savedId="+row.id));
    assert.equal(calls.length,2);
    assert.equal(state.job?.status,"completed");
  } finally {client.detach();}
  console.log("PASS encrypted library, account/profile isolation, scope, limit, delete, fresh search after stale restore");
} finally {rmSync(dir,{recursive:true,force:true});}
import {differences,retailSnapshot} from "../lib/wow/gear/comparison.ts";
const result={profileFingerprint:"same",engine:"SimulationCraft test",baselineDps:100,settings:{scenario:"aoe"},
  plan:{dps:105,costCopper:0,items:[{activityId:"cave",target:{itemId:2,name:"Ring",slotType:"FINGER_2",encounterName:"Boss"}}]},
  activities:[{name:"Dungeon",id:"cave"}]};
const a=retailSnapshot(result),b=retailSnapshot({...result,plan:{dps:111,costCopper:1,items:[]}});
assert.equal(differences(a,b).dps,6);
assert.equal(differences(a,b).slots[0].left.source,"Dungeon · Boss");
for(const change of [{edition:"forever"},{engine:"Other"},{scenario:"execute"},{baseline:101},{profile:"other"}]) {
  assert.equal(differences(a,{...b,...change}).dps,null);
}
