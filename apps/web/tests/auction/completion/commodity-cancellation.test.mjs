import assert from 'node:assert/strict';
import test from 'node:test';
import { readFile } from 'node:fs/promises';
import { stripTypeScriptTypes } from 'node:module';
import vm from 'node:vm';
import { checkInterval, readPublicMarket, savePublicMarket, watchMarket } from '../../../lib/wow/auctionMarketCache.ts';
import { parseAuctionListings } from '../../../lib/wow/auctionBrowser.ts';
import { summarizeAuctions } from '../../../lib/wow/auctionMarketSummary.ts';

async function heldSnapshotAdapter() {
  let release, fail, calls=0;
  const held=new Promise((resolve,reject)=>{release=resolve;fail=reject;});
  const source=await readFile(new URL('../../../lib/wow/auctionBrowserData.ts',import.meta.url),'utf8');
  const code=stripTypeScriptTypes(source,{mode:'strip'}).replace(/^import .*;\s*$/gm,'').replace(/^export /gm,'');
  const adapter=new vm.Script(code+'\n;({exactCommodityPrices})').runInNewContext({
    checkInterval,readPublicMarket,savePublicMarket,watchMarket,
    parseAuctionListings,summarizeAuctions,Map,Set,WeakMap,Date,Number,JSON,Buffer,URL,URLSearchParams,AbortSignal,
    process:{env:{BATTLENET_CLIENT_ID:'synthetic',BATTLENET_CLIENT_SECRET:'synthetic'}},
    fetch:async url=>{
      if(url==='https://oauth.battle.net/token') return Response.json({access_token:'synthetic',expires_in:3600});
      assert.equal(new URL(url).pathname,'/data/wow/auctions/commodities');calls++;
      await held;
      return Response.json({auctions:[{id:1,item:{id:950001},quantity:3,unit_price:20},{id:2,item:{id:950001},quantity:2,unit_price:30}]},
        {headers:{'last-modified':new Date().toUTCString()}});
    },
  });
  return {...adapter,release,fail,get calls(){return calls;}};
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));

test('real exact-price adapter cancels one shared-snapshot waiter while another completes without duplicate upstream',async()=>{
  const h=await heldSnapshotAdapter(),controller=new AbortController();
  const first=h.exactCommodityPrices('eu',[950001],{signal:controller.signal});
  let secondDone=false;
  const second=h.exactCommodityPrices('eu',[950001],{refresh:true}).then(value=>{secondDone=true;return value;});
  await tick();assert.equal(h.calls,1);
  const rejected=assert.rejects(first,error=>error.name==='AbortError');controller.abort();await rejected;
  assert.equal(secondDone,false,'Cancellation must settle before the shared transport');
  h.release();const result=await second;
  assert.deepEqual(JSON.parse(JSON.stringify(result.prices)),{'950001':{ladder:[[20,3],[30,2]]}});
  assert(result.sourceUpdatedAt);assert.equal(h.calls,1);
  await h.exactCommodityPrices('eu',[950001]);assert.equal(h.calls,1,'Completed snapshot remains cached');
});

test('cancelled exact-price waiter consumes late shared transport failure and pre-aborted calls do not fetch',async()=>{
  const h=await heldSnapshotAdapter(),controller=new AbortController();
  controller.abort();await assert.rejects(h.exactCommodityPrices('eu',[950001],{signal:controller.signal}),error=>error.name==='AbortError');
  assert.equal(h.calls,0);
  const active=new AbortController(),pending=h.exactCommodityPrices('eu',[950001],{signal:active.signal});
  await tick();assert.equal(h.calls,1);
  const rejected=assert.rejects(pending,error=>error.name==='AbortError');active.abort();await rejected;
  // node:test treats an unhandled late rejection as a failure even after this test ends.
  h.fail(new Error('synthetic late transport failure'));await tick();await tick();
});

test('server-confirmed identical prices reuse all quantity tiers; changed data replaces the ladder',async()=>{
  const source=await readFile(new URL('../../../lib/wow/auctionBrowserData.ts',import.meta.url),'utf8');
  const code=stripTypeScriptTypes(source,{mode:'strip'}).replace(/^import .*;\s*$/gm,'').replace(/^export /gm,'');
  const date=new Date(Date.now()-3_600_000).toUTCString(), newer=new Date().toUTCString();
  let calls=0, summaries=0;
  const adapter=new vm.Script(code+'\n;({exactCommodityPrices})').runInNewContext({
    checkInterval,readPublicMarket,savePublicMarket,watchMarket,
    parseAuctionListings,summarizeAuctions:rows=>{summaries++;return summarizeAuctions(rows);},
    Map,Set,WeakMap,Date,Number,JSON,Buffer,URL,URLSearchParams,AbortSignal,
    process:{env:{BATTLENET_CLIENT_ID:'synthetic',BATTLENET_CLIENT_SECRET:'synthetic'}},
    fetch:async (url,options)=>{
      if(url==='https://oauth.battle.net/token')return Response.json({access_token:'fixture',expires_in:3600});
      calls++;
      assert.equal(options.headers['If-Modified-Since'],calls===1?undefined:date);
      if(calls===2)return new Response(null,{status:304});
      return Response.json({auctions:[{id:1,item:{id:900001},quantity:3,unit_price:100},{id:2,item:{id:900001},quantity:4,unit_price:calls===1?150:180}]},
        {headers:{'last-modified':calls===1?date:newer}});
    },
  });
  const get=()=>adapter.exactCommodityPrices('eu',[900001],{refresh:true});
  const a=await get(),b=await get(),c=await get();
  assert.deepEqual(a.prices,b.prices);assert.equal(a.sourceUpdatedAt,b.sourceUpdatedAt);
  assert.deepEqual(JSON.parse(JSON.stringify(c.prices[900001].ladder)),[[100,3],[180,4]]);
  assert.notEqual(b.sourceUpdatedAt,c.sourceUpdatedAt);assert.equal(summaries,2);assert.equal(calls,3);
});

test('a catalog larger than 512 IDs gets its last price from the same snapshot',async()=>{
  const h=await heldSnapshotAdapter(), ids=Array.from({length:700},(_,i)=>949302+i);
  const priced=h.exactCommodityPrices('eu',ids,{refresh:true});
  await tick();h.release();
  const {prices}=await priced;
  assert.deepEqual(JSON.parse(JSON.stringify(prices[ids.at(-1)])),{ladder:[[20,3],[30,2]]});
  assert.equal(h.calls,1);
});
