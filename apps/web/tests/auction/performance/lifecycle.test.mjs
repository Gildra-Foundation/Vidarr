import assert from 'node:assert/strict';
import test from 'node:test';
import {enqueueAuctionGearJob,getAuctionGearJob,cancelAuctionGearJob} from '../../../lib/wow/auctionGearJobs.ts';
const tick=()=>new Promise(resolve=>setImmediate(resolve));
test('expired upstream completion cannot resurrect a removed job',async()=>{
 let resolve,progress;
 const job=enqueueAuctionGearJob('expiry-fixture',async(_signal,p)=>{progress=p;return new Promise(r=>resolve=r)});
 globalThis.__gildraAuctionJobs.get(job.id).expires=0;
 assert.equal(getAuctionGearJob('expiry-fixture',job.id),null);
 progress({phase:'catalog',completed:1,total:2});
 resolve({searchId:'late'}); await tick();
 assert.equal(getAuctionGearJob('expiry-fixture',job.id),null);
});
test('cancel preserves progress and fences an upstream ignoring abort',async()=>{
 let resolve;
 const job=enqueueAuctionGearJob('cancel-fixture',async(_signal,p)=>{
 p({phase:'catalog',completed:1,total:2});return new Promise(r=>resolve=r);
 });
 cancelAuctionGearJob('cancel-fixture',job.id);
 resolve({searchId:'late'});await tick();
 const retained=getAuctionGearJob('cancel-fixture',job.id);
 assert.equal(retained.status,'cancelled');assert.equal(retained.result,null);
 assert.equal(retained.progress.completed,1);
});
