import assert from 'node:assert/strict';
import {registerHooks} from 'node:module';
import test from 'node:test';
const state={records:new Map(),entities:new Map(),pages:[],details:[],fail:false,hold:null};globalThis.__warmCatalog=state;
const url=s=>'data:text/javascript,'+encodeURIComponent(s);
const hook=registerHooks({resolve(s,c,next){if(s==='@/lib/api/client')return{url:url(`const s=globalThis.__warmCatalog;
export async function getCatalogPage(i){s.pages.push(i);if(s.hold)await s.hold;i.signal?.throwIfAborted();if(s.fail)throw Error('offline_catalog_failure');return{data:i.externalIds.flatMap(id=>s.records.has(id)?[structuredClone(s.records.get(id))]:[]),pagination:{hasMore:false}};}
export async function getCatalogEntity(id,locale,dataset,fresh,signal){s.details.push({id,locale});signal?.throwIfAborted();if(s.fail)throw Error('offline_catalog_failure');return structuredClone(s.entities.get(id+':'+locale)??null);}`),shortCircuit:true};return next(s,c);}});
const {lookupGearRecords,lookupGearEntities}=await import('../../../lib/wow/gearCandidateRepository.ts');let next=1000000;
function fixtures(count=2){const ids=Array.from({length:count},(_,i)=>next+i);next+=count+10;for(const id of ids){const r={id:'offline-'+id,externalId:id,type:'item',slug:'offline-'+id,name:'Offline item '+id,highlights:[{key:'inventory_type',value:'Wrist'}],tooltip:{blocks:[{type:'item_registry',class_id:4,subclass_id:4,inventory_type:9}]}};state.records.set(id,r);for(const locale of ['en_US','ru_RU'])state.entities.set(r.id+':'+locale,{...structuredClone(r),payload:{ItemClass:4},tooltip:{blocks:[...r.tooltip.blocks,{type:'acquisition',text:locale}]}});}return ids;}
const signal=()=>new AbortController().signal;
const records=(ids,locale='ru_RU',extra={})=>lookupGearRecords(ids,locale,extra.classId,extra.level,extra.signal??signal(),true);
const details=(ids,locale='ru_RU')=>lookupGearEntities(ids,locale,signal(),{includeSources:false,auctionCache:true});
test('positive auction facts survive a minute-long calculation before the next budget',async()=>{
 const ids=fixtures(),original=Date.now;let now=original();Date.now=()=>now;
 try{
  const firstRecords=await records(ids),firstDetails=await details(ids);
  const before={pages:state.pages.length,details:state.details.length};now+=60001;
  assert.deepEqual(await records(ids),firstRecords);assert.deepEqual(await details(ids),firstDetails);
  assert.equal(state.pages.length,before.pages,'A completed minute-long search must not make the next budget reload all known summaries');
  assert.equal(state.details.length,before.details,'Known equipped/item details should remain warm too');
 }finally{Date.now=original;}
});
test('auction summary reuse is opt-in and returns unchanged detached facts',async()=>{const ids=fixtures(),before=state.pages.length;const first=await records(ids);assert.deepEqual(await records(ids),first);assert.equal(state.pages.length-before,1);await lookupGearRecords(ids,'ru_RU',undefined,undefined,signal());assert.equal(state.pages.length-before,2);});
test('auction equipment omits unused acquisition requests and reuses localized details',async()=>{const ids=fixtures(),before=state.details.length;const first=await details(ids);assert.equal(state.details.length-before,ids.length);assert.deepEqual(await details(ids),first);assert.equal(state.details.length-before,ids.length);assert(first.every(r=>r.tooltip.blocks.filter(b=>b.type==='acquisition').every(b=>b.text==='ru_RU')));assert(first.every(r=>r.payload.ItemClass===4));});
test('caller mutations cannot poison cached summary and detailed constraints',async()=>{const ids=fixtures();const a=await records(ids);a[0].name='poison';a[0].highlights[0].value='poison';assert.notEqual((await records(ids))[0].name,'poison');assert.notEqual((await records(ids))[0].highlights[0].value,'poison');const b=await details(ids);b[0].payload.ItemClass=19;b[0].tooltip.blocks[0].class_id=19;const c=await details(ids);assert.equal(c[0].payload.ItemClass,4);assert.equal(c[0].tooltip.blocks[0].class_id,4);});
test('locale and summary filter dimensions remain isolated',async()=>{const ids=fixtures(),before=state.pages.length;await records(ids);await records(ids,'en_US');await records(ids,'ru_RU',{classId:4});await records(ids,'ru_RU',{level:81});assert.equal(state.pages.length-before,4);await records(ids,'ru_RU',{level:81});assert.equal(state.pages.length-before,4);const n=state.details.length;await details(ids);await details(ids,'en_US');assert.equal(state.details.length-n,ids.length*2);});
test('negative facts expire so repaired catalog entries become visible',async()=>{const ids=fixtures(1),r=state.records.get(ids[0]),entity=state.entities.get(r.id+':ru_RU'),original=Date.now;let now=original();Date.now=()=>now;try{state.records.delete(ids[0]);assert.deepEqual(await records(ids),[]);state.records.set(ids[0],r);const before=state.pages.length;assert.deepEqual(await records(ids),[]);assert.equal(state.pages.length,before);now+=60001;assert.equal((await records(ids)).length,1);state.entities.delete(r.id+':ru_RU');assert.deepEqual(await details(ids),[]);state.entities.set(r.id+':ru_RU',entity);assert.deepEqual(await details(ids),[]);now+=60001;assert.equal((await details(ids)).length,1);}finally{Date.now=original;}});
test('positive fact five-minute TTL refreshes changed metadata',async()=>{const ids=fixtures(1),original=Date.now;let now=original();Date.now=()=>now;try{await records(ids);await details(ids);state.records.get(ids[0]).name='Repaired';state.entities.get('offline-'+ids[0]+':ru_RU').payload.ItemClass=19;now+=5*60000+1;assert.equal((await records(ids))[0].name,'Repaired');assert.equal((await details(ids))[0].payload.ItemClass,19);}finally{Date.now=original;}});
test('failed fetches do not populate either cache',async()=>{const ids=fixtures();state.fail=true;try{await assert.rejects(records(ids),/offline_catalog_failure/);}finally{state.fail=false;}assert.equal((await records(ids)).length,2);state.fail=true;try{await assert.rejects(details(ids),/offline_catalog_failure/);}finally{state.fail=false;}assert.equal((await details(ids)).length,2);});
test('aborted lookup cannot cache partial facts and a hit still checks cancellation',async()=>{const ids=fixtures();let release;state.hold=new Promise(r=>{release=r;});const c=new AbortController(),before=state.pages.length;const pending=records(ids,'ru_RU',{signal:c.signal});c.abort();release();await assert.rejects(pending);state.hold=null;await records(ids);assert.equal(state.pages.length-before,2);const cancelled=new AbortController();cancelled.abort();await assert.rejects(records(ids,'ru_RU',{signal:cancelled.signal}));});
test('summary retention remains bounded across diverse catalog traffic',async()=>{const ids=fixtures(12001);await records(ids);state.records.get(ids[0]).name='Evicted then repaired';assert.equal((await records([ids[0]]))[0].name,'Evicted then repaired');});
test('detail retention has its own bound',async()=>{const ids=fixtures(8193);await details(ids);state.entities.get('offline-'+ids[0]+':ru_RU').payload.ItemClass=19;assert.equal((await details([ids[0]]))[0].payload.ItemClass,19);});
test.after(()=>{hook.deregister();delete globalThis.__warmCatalog;});

test('speculative details are bounded, cancellable and usable by the foreground search',async()=>{
  const {prefetchAuctionDetails}=await import('../../../lib/wow/gearCandidateRepository.ts');
  const ids=fixtures(520), batch=ids.map(id=>state.records.get(id));
  const start=state.details.length;
  assert.equal(prefetchAuctionDetails(batch,'ru_RU',AbortSignal.abort()),undefined);
  const stop=prefetchAuctionDetails(batch,'ru_RU',signal());
  assert.equal(typeof stop,'function');
  assert.equal(prefetchAuctionDetails(batch,'ru_RU',signal()),undefined);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(state.details.length-start,512);
  await details(ids);
  assert.equal(state.details.length-start,520);
  stop();
  const nextBatch=fixtures(50).map(id=>state.records.get(id));
  const cancel=prefetchAuctionDetails(nextBatch,'ru_RU',signal());
  cancel();
  await new Promise(resolve=>setImmediate(resolve));
  assert.ok(state.details.length-start<=528);
});
