// Exercise the actual HTTP handlers, client backoff and queue in one isolated process.
// An optional local adapter supplies a snapshot runner, never credentials in the report.
import assert from "node:assert/strict";
import {registerHooks} from "node:module";
import {AsyncLocalStorage} from "node:async_hooks";
import {setTimeout as delay} from "node:timers/promises";
import {GearFarmClient} from "../lib/wow/gearFarm/client.ts";
import {parseFarmScope} from "../lib/wow/gearFarm/recovery.ts";

export async function burst({users=16,run,settings={},fast=false}) {
  const started=Date.now(), initialCpu=process.cpuUsage();
  const elapsed=()=>Date.now()-started;
  const rows=Array.from({length:users},(_,index)=>({index,posts:0,refused:0,starts:0,positions:[]}));
  const context=new AsyncLocalStorage();
  let active=0,peak=0;
  globalThis.__burst={
    auth:async()=>({battleNetAccessToken:"fixture-"+context.getStore().index}),
    execute:async(input,owner,signal,progress)=>{
      const row=rows[Number(owner.slice(8))];
      row.starts++;
      row.waitMs=elapsed();
      peak=Math.max(peak,++active);
      try {
        if(run)return await run(input,row.index,signal,progress);
        await delay(50,undefined,{signal});
        return {activities:[],coverage:{}};
      } finally {active--;row.endMs=elapsed();}
    }
  };
  const hooks=registerHooks({resolve(specifier,ctx,next){
    const source=specifier==="@/auth"?"export const auth=globalThis.__burst.auth":
      specifier==="@/lib/wow/gearFarm/runner"?"export const runGearFarmPlan=globalThis.__burst.execute":null;
    if(source)return {url:"data:text/javascript,"+encodeURIComponent(source),shortCircuit:true};
    return next(specifier==="next/server"?"next/server.js":specifier,ctx);
  }});
  try {
    const route=await import("../app/api/wow/gear-farm-plans/route.ts");
    await Promise.all(rows.map(row=>context.run(row,async()=>{
      const scope=parseFarmScope({characterSlug:"sample-"+row.index,profileKey:"test",locale:"en",...(typeof settings==="function"?settings(row.index):settings)});
      let final,nonce;
      const client=new GearFarmClient(scope,state=>{
        final=state;
        const pos=state.job?.queuePosition;
        if(pos && pos!==row.positions.at(-1))row.positions.push(pos);
      },{...(fast?{wait:async(ms,signal)=>delay(ms>=5000?20:5,undefined,{signal})}:{}),
        fetch:async(path,init)=>{
          const method=init.method??"GET";
          if(method==="POST"){
            row.posts++;
            const id=JSON.parse(init.body).clientRequestId;
            nonce??=id;
            assert.equal(nonce,id);
          }
          const res=await route[method](new Request("https://test.invalid"+path,init));
          if(res.status===429) {
            assert.equal(res.headers.get("Retry-After"),"5");
            row.refused++;
          }
          return res;
        }});
      try {
        await client.recover();
        await client.start();
        row.status=final.job?.status;
        row.error=final.error??final.job?.error;
        row.coverage=final.job?.result?.coverage;
      } finally {client.detach();}
    })));
    const cpu=process.cpuUsage(initialCpu);
    const output={users,peak,elapsedMs:elapsed(),cpuMs:Math.round((cpu.user+cpu.system)/1000),
      peakRssKiB:process.resourceUsage().maxRSS,rows};
    console.log(JSON.stringify(output));
    assert.equal(peak,2);
    assert(rows.every(r=>r.starts===1 && r.status==="completed" && r.posts===r.refused+1));
    assert(rows.some(r=>r.refused>0) && rows.some(r=>r.positions.includes(8)));
  } finally {hooks.deregister();delete globalThis.__burst;}
}
