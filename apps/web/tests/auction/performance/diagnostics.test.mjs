import test from 'node:test';
import assert from 'node:assert/strict';
import { createAuctionGearDiagnostics } from '../../../lib/wow/auctionGearDiagnostics.ts';
test('diagnostics separate queue/compute, retain first comparison and count failures', async () => {
 let now=10; const d=createAuctionGearDiagnostics(()=>now);
 await d.measure('queue',async()=>{now+=7;});
 await d.measure('compute',async()=>{now+=11;});
 d.comparison(); d.step(); d.cacheHit(); now+=3; d.comparison();
 await assert.rejects(d.measure('discovery',async()=>{now+=2;throw new Error('offline');}),/offline/);
 assert.deepEqual(d.snapshot(),{discovery:2,queue:7,compute:11,task:0,aborts:0,timeouts:0,steps:1,cacheHits:1,errors:1,comparisons:2,firstComparisonMs:18,totalMs:23});
});
