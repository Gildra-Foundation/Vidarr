/** Frozen Retail neck control. Run from the repository root with the auction
 * module resolver, private snapshot directory, copper budget and optional
 * previous summary. Only send the profile to the local DEV worker. */
import fs from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const root=process.cwd();
const load=name=>import(pathToFileURL(root+'/apps/web/lib/wow/'+name+'.ts'));
const {advanceAuctionGearExhaustiveEnhancements:advance}=await load('auctionGearExhaustiveEnhancements');
const {prepareGearLoadout,nativeGearSimulationMeasurement}=await load('gearSimulation');
const {applyOwnedAuctionGearChanges}=await load('auctionGearEnhancedConfiguration');
const [directory,amount,previous]=process.argv.slice(2);
assert(directory && amount,"Supply frozen snapshot directory and budget in copper");
const dir=directory+'/';
const read=p=>JSON.parse(fs.readFileSync(dir+p));
const input=read('prepared-neck10000-lvl90.json');
const manifest=read('public-snapshot/manifest.json');
const stamp=new Date(manifest.commodities.source).toISOString();
assert.equal(stamp,input.market.sourceUpdatedAt.replace('Z','.000Z'));
const epoch=Date.parse(manifest.commodities.capturedAt);
Date.now=()=>epoch;
const levels=new Map();
for(const a of JSON.parse(gunzipSync(fs.readFileSync(dir+'public-snapshot/commodities.json.gz'))).auctions){
 const k=a.item.id;
 if(!levels.has(k))levels.set(k,new Map());
 const prices=levels.get(k);
 prices.set(a.unit_price,(prices.get(a.unit_price)??0)+a.quantity);
}
const quote=async(_,ids)=>({sourceUpdatedAt:stamp,fetchedAt:new Date(epoch).toISOString(),
 prices:Object.fromEntries(ids.filter(id=>levels.has(id)).map(id=>[id,{ladder:[...levels.get(id)].sort((a,b)=>a[0]-b[0])}]))});
const digest=x=>createHash('sha256').update(JSON.stringify(x)).digest('hex');
const worker=process.env.GEAR_TEST_WORKER;
assert.match(worker,/^http:\/\/127\.0\.0\.1:[0-9]+$/);
const signal=new AbortController().signal;
const budgetCopper=Number(amount);
assert(Number.isSafeInteger(budgetCopper)&&budgetCopper>0);
const options=input.options.filter(o=>o.costCopper<=budgetCopper).sort((a,b)=>a.costCopper-b.costCopper).slice(0,1);
assert.equal(options.length,1);
const records=[],cache=new Map();
let fights=0,gems=0,enchants=0;
async function simulate(selections,signal,owned=[]){
 signal.throwIfAborted();
 const gear=prepareGearLoadout({selections,equipment:input.equipment,loadout:input.loadout,specId:input.specId});
 const body={spec:input.spec,...input.encounter,actionListMode:'native',talentLoadout:input.activeTalentLoadout,
 armory:{profile:input.profile,specializations:input.specializations,equipment:applyOwnedAuctionGearChanges(gear.equipment,owned)},
 ...(gear.changes.length?{gearChanges:gear.changes}:{}),precision:'auction-finalist'};
 const key=digest(body);
 if(cache.has(key))return cache.get(key);
 if(owned.some(o=>o.gems.length))gems++;
 if(owned.some(o=>o.enchantId)||selections.some(o=>o.customization?.enchantId))enchants++;
 const response=await fetch(worker+'/v1/wow/rotation/simulations',{method:'POST',
   headers:{'content-type':'application/json','x-gildra-auction-search':'1'},body:JSON.stringify(body),redirect:'error',signal:AbortSignal.timeout(210000)});
 assert.ok(response.ok,String(response.status));
 const score=nativeGearSimulationMeasurement(await response.json());
 assert.equal(score.iterations,750);
 cache.set(key,score);
 records.push({key,score});
 fights+=score.iterations;
 return score;
}
const start=performance.now();
const baseline=await simulate([],signal);
let state,result,turns=0;
do{
 const next=await advance({...input,options,budgetCopper,level:input.profile.level,region:'eu',engine:baseline.engine,
 profileFingerprint:digest([input.profile,input.equipment,input.specializations]),objective:'value',baseline,
 simulate,signal,shouldYield:()=>false,state,onState:s=>state=s,quote,
 simulationConcurrency:2,simulationBatchSize:1,simulationOwnedBatch:true});
 state=JSON.parse(JSON.stringify(next.state));result=next.result;
 assert(++turns<100);
}while(!result.complete);
const summary={budgetCopper,options:options.length,turns,checked:state.equipmentChecked,gems,enchants,
 calls:records.length,fights,score:digest(records.sort((a,b)=>a.key.localeCompare(b.key))),result:digest(result.recommendations),reasons:result.reasons,
 recommendations:result.recommendations.map(r=>[r.label,r.configuration.totalCopper,r.comparison.deltaDps]),
 wall:(performance.now()-start)/1000};
assert.equal(result.traversal,'exhaustive');
assert.equal(summary.checked,2);
assert(summary.gems>0 && summary.enchants>0);
assert(summary.recommendations.length>0);
for(const [,cost] of summary.recommendations)assert(cost>=0 && cost<=budgetCopper);
if(previous){
 const {wall,...expected}=JSON.parse(fs.readFileSync(previous,'utf8'));
 assert.deepEqual({...summary,wall:0},{...expected,wall:0});
}
console.log(JSON.stringify(summary));
