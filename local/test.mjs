import {test} from "node:test";
import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {once} from "node:events";
import {mkdtemp,rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {setTimeout as delay} from "node:timers/promises";
import {createInterface} from "node:readline";

test("local UI, native routes and worker integration", {timeout:180000}, async t=>{
  const dir=await mkdtemp(join(tmpdir(),"vidarr-test-"));
  const child=spawn(process.execPath,["local/server.mjs"],{stdio:["ignore","pipe","inherit"],
    env:{PATH:process.env.PATH,HOME:process.env.HOME,PORT:"0",VIDARR_STATE:dir}});
  t.after(async()=>{
    if(child.exitCode===null && !child.signalCode){
      const ended=once(child,"exit");child.kill();await ended;
    }
    await rm(dir,{recursive:true,force:true});
  });
  const reader=createInterface({input:child.stdout});
  const line=await reader[Symbol.asyncIterator]().next();
  const origin=line.value?.split(" ").at(-1);
  assert.match(origin||"",/^http:\/\/127\.0\.0\.1:\d+$/);
  const post=async(path,data)=>fetch(origin+path,{method:"POST",headers:{origin,"content-type":"application/json"},body:JSON.stringify(data)});
  const config=await (await fetch(origin+"/local/config")).json();
  assert.ok(config.catalog>4000);
  assert.equal(config.live,false);
  assert.match(await (await fetch(origin+"/")).text(),/ui.js/);
  assert.equal((await fetch(origin+"/.env.local")).status,404);
  assert.equal((await fetch(origin+"/local/config",{headers:{origin:"http://example.org"}})).status,403);
  assert.equal((await post("/local/import",{armory:{}})).status,400);
  const active=await fetch(origin+"/api/wow/auction-gear-plans?active=1");
  assert.deepEqual((await active.json()).activeJob,null);
  assert.equal((await post("/api/wow/gear-profiles",{})).status,400);
  await t.test("WoWSims re-simulates an imported profile without Blizzard credentials",{skip:!config.forever},async()=>{
    const api="/api/wow/forever/auction";
    const options=await (await fetch(origin+api)).json();
    assert.ok(options.locations.length);
    assert.ok(options.profiles.some(p=>p.id==="mage-fire"));
    const {gunzipSync}=await import("node:zlib");
    const {readFileSync}=await import("node:fs");
    const profile=JSON.parse(gunzipSync(readFileSync("scripts/forever-auction/reference/controls.json.gz")))["mage-fire"];
    const mage=profile.raid.parties[0].players[0];
    Object.assign(mage,{profession1:"Engineering",profession2:"Tailoring"});
    mage.equipment.items[1]={};
    const reply=await post(api,{profile,source:"loot",locations:["the-deadmines"],mode:"quick",slots:[1],budgetGold:0});
    let result=await reply.json();
    assert.ok(reply.ok,result.error);
    while(["queued","running"].includes(result.state)){
      await delay(500);
      result=await (await fetch(origin+api+"?id="+result.id)).json();
    }
    assert.equal(result.state,"done",result.reason);
    assert.ok(result.baselineDps>0 && result.simulationFights>=750);
  });
});
