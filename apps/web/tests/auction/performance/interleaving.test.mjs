import assert from 'node:assert/strict';
import test from 'node:test';
import {harness,record,offer} from '../completion/priority-feedback-harness.mjs';
test('bounded discovery turns converge without duplicate native comparisons',async()=>{
 const entities=Array.from({length:200},(_,i)=>record(i+1));
 const h=await harness({entities,offers:entities.map(row=>({...offer(1,row.externalId),itemId:row.externalId}))});
 const run=await h.start();let result=run.result,steps=1;
 while(!result.searchComplete){
 assert(steps++<100,'bounded discovery must eventually traverse the domain');
 result=await h.runner.continueAuctionGearSearch(run.entry,h.signal(),h.progress,'synthetic');
 }
 assert.equal(result.items.length,200);assert.equal(result.pendingItems,0);
 const measured=h.state.simulationOrder.filter(selection=>selection.length===1).flat();
 assert.equal(measured.length,200);assert.equal(new Set(measured).size,200);
 assert.equal(h.state.simulationCalls,201,'one baseline plus each unique effect');
});
