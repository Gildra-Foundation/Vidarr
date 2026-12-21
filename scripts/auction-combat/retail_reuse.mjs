/** Compare the actual private Retail bridge with and without process-local
 * score reuse. Restrict the refresh to exact variants from the first market. */
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";
import {stripTypeScriptTypes} from "node:module";
import vm from "node:vm";
import * as gear from "../../apps/web/lib/wow/gearSimulation.ts";
import * as mechanical from "../../apps/web/lib/wow/auctionGearMechanicalCache.ts";
import {createAuctionGearDiagnostics} from "../../apps/web/lib/wow/auctionGearDiagnostics.ts";
import {auctionGearProfileFingerprint} from "../../apps/web/lib/wow/auctionGearFingerprint.ts";
import {auctionAppliedStatsKey} from "../../apps/web/lib/wow/auctionGearEffects.ts";
import {ignoresItemContext} from "../../apps/web/lib/wow/gearItemModifiers.ts";
import {assertFreshMarket,matchAuctionVariant,parseAuctionOffers} from "../../apps/web/lib/wow/auctionMarket.ts";

const [fixture,other]=process.argv.slice(2);
const worker=process.env.GEAR_TEST_WORKER;
assert.match(worker,/^http:\/\/127\.0\.0\.1:[0-9]+$/);
const input=JSON.parse(readFileSync(fixture));
const next=JSON.parse(readFileSync(other));
const offers=parseAuctionOffers(next);
const original=[],refreshed=[];
for(const option of input.options){
  const lot=offers.filter(o=>o.buyoutCopper<=input.budgetCopper &&
    matchAuctionVariant(o,option.candidate)?.key===option.variantKey)
    .sort((a,b)=>a.buyoutCopper-b.buyoutCopper)[0];
  if(!lot)continue;
  original.push(option);
  refreshed.push({...option,id:String(lot.auctionId),auctionId:lot.auctionId,
    quantity:lot.quantity,costCopper:lot.buyoutCopper});
}
assert(original.length>0);
assert(original.some((o,i)=>o.costCopper!==refreshed[i].costCopper));
const source=readFileSync(new URL("../../apps/web/lib/wow/auctionGearRunner.ts",import.meta.url),"utf8");
const code=stripTypeScriptTypes(source.slice(source.indexOf("function createAuctionSimulator(")))+";createAuctionSimulator";
// Use an independent monotonic cache clock. Historical price snapshots
// retain their own timestamps and never determine the simulated cache age.
let age=0;
const cache=mechanical.createAuctionGearMechanicalCache(()=>age);
const engine="SimulationCraft 1210-01 · 18428cd";
const hash=rows=>createHash("sha256").update(JSON.stringify(rows)).digest("hex");
const owner=hash("anonymous-qa-control");
async function run(label,options,stamp){
  const metrics=createAuctionGearDiagnostics();
  let requests=0, fights=0;
  const create=vm.runInNewContext(code,{...gear,...mechanical,auctionGearMechanicalCache:cache,
    auctionGearProfileFingerprint,auctionAppliedStatsKey,ignoresItemContext,metricsFor:()=>metrics,
    assertFreshMarket:market=>assertFreshMarket(market,Date.parse(stamp)+10000),
    AbortSignal,AbortController,process:{env:{ROTATION_WORKER_URL:worker}},
    fetch:async(url,params)=>{
      assert(url.startsWith(worker+"/"));
      const res=await fetch(url,{...params,redirect:"error"});
      if(params.body){
        requests++;
        const dto=await res.clone().json();
        for(const row of dto.results??[dto])fights+=row.iterations;
      }
      return res;
    }});
  const simulate=create({owner,armory:input,loadout:input.loadout,specId:input.specId,specSlug:input.spec,
    scenario:input.encounter.scenario,encounter:input.encounter,market:{sourceUpdatedAt:stamp},engine:()=>engine});
  const signal=new AbortController().signal;
  const cpu=process.cpuUsage();
  const start=performance.now();
  assert.equal(await simulate.concurrency(signal),2);
  const rows=[];
  for(const mode of ["quick-probe","certified-candidate","finalist"]){
    const choices=mode==="finalist"?options.slice(0,2):options;
    const scores=await Promise.all(choices.map(o=>simulate([o],signal,undefined,mode)));
    for(const score of scores)assert.equal(score.iterations,mode==="quick-probe"?32:mode==="finalist"?750:100);
    rows.push(scores.map(s=>[s.engine,s.iterations,s.dps,s.dpsError,s.confidence]));
  }
  const usage=process.cpuUsage(cpu);
  console.log(JSON.stringify({label,age,clientCpuMs:(usage.user+usage.system)/1000,peakKiB:process.resourceUsage().maxRSS,offers:options.length,requests,fights,seconds:(performance.now()-start)/1000,signature:hash(rows)}));
  return rows;
}
const old=input.market.sourceUpdatedAt;
const initial=await run("cold",original,old);
assert.deepEqual(await run("same",original,old),initial);
age=65*60000;
const warmed=await run("refresh",refreshed,next.sourceUpdatedAt);
cache.clear();
assert.deepEqual(await run("independent",refreshed,next.sourceUpdatedAt),warmed);
assert.deepEqual(initial,warmed);
if(process.argv.includes("--budget")){
  // Filter anew on each market. The first two affordable finalists may
  // differ from the original pair and must then be measured in full.
  for(const [market,options,stamp] of [["initial",original,old],["updated",refreshed,next.sourceUpdatedAt]]){
    const costs=[...new Set(options.map(row=>row.costCopper))].sort((a,b)=>a-b);
    assert(costs.length>1);
    const limit=costs[Math.floor((costs.length-1)/2)];
    const affordable=options.filter(row=>row.costCopper<=limit);
    assert(affordable.length>0 && affordable.length<options.length);
    assert(affordable.every(row=>row.quantity>=1 && row.auctionId));
    cache.clear();
    await run(market+"-original-budget",options,stamp);
    const reduced=await run(market+"-reduced",affordable,stamp);
    cache.clear();
    assert.deepEqual(await run(market+"-reduced-cold",affordable,stamp),reduced);
  }
}
