import test from 'node:test';
import assert from 'node:assert/strict';
import { createAuctionGearDiagnostics } from '../../../lib/wow/auctionGearDiagnostics.ts';
test('diagnostics separate queue/compute, retain first comparison and count failures', async () => {
 let now=10; const d=createAuctionGearDiagnostics(()=>now);
 await d.measure('queue',async()=>{now+=7;});
 await d.measure('compute',async()=>{now+=11;});
 d.comparison(); d.step(); d.cacheHit(); now+=3; d.comparison();
 await assert.rejects(d.measure('discovery',async()=>{now+=2;throw new Error('offline');}),/offline/);
 assert.deepEqual(d.snapshot(),{discovery:2,queue:7,compute:11,workerQueue:null,simulation:0,candidates:0,simulations:0,task:0,aborts:0,timeouts:0,steps:1,cacheHits:1,errors:1,comparisons:2,firstComparisonMs:18,totalMs:23});
});

test('trusted worker timing separates unknown from measured zero', () => {
 const d=createAuctionGearDiagnostics();
 assert.equal(d.snapshot().compute,null);
 d.workerTiming('junk, native;dur=-2'); assert.equal(d.snapshot().compute,null);
 d.workerTiming('queue;dur=2.125, native;dur=0.000');
 assert.equal(d.snapshot().compute,0); assert.equal(d.snapshot().workerQueue,2.125);
 d.workerTiming('native;dur=3.500'); assert.equal(d.snapshot().compute,3.5);
});
test('timeouts, cancellation and ordinary errors remain distinct', () => {
 const d=createAuctionGearDiagnostics();
 d.failure(new DOMException('deadline','TimeoutError'));
 d.failure(new DOMException('cancelled','AbortError'));
 d.failure(new Error('upstream'));
 assert.equal(d.snapshot().timeouts,1);
 assert.equal(d.snapshot().aborts,1);
 assert.equal(d.snapshot().errors,1);
});
