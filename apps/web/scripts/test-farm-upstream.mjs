import assert from "node:assert/strict";
import {getCharacterAuctionMarket} from "../lib/wow/auctionMarketProvider.ts";
import {createGearFarmJobStore} from "../lib/wow/gearFarm/jobs.ts";
import {setTimeout as delay} from "node:timers/promises";

const character={region:"eu",realm:{slug:"test"}};
const original=globalThis.fetch;
const run=()=>getCharacterAuctionMarket(character,"test",{refresh:true});
const market=stamp=>Response.json({auctions:[{id:1,item:{id:123},quantity:1,buyout:100}]},
  {headers:{"Last-Modified":new Date(stamp).toUTCString()}});
let next;
try {
  globalThis.fetch=async url=>url.includes("/realm/")
    ?Response.json({connected_realm:{href:"https://eu.api.blizzard.com/data/wow/connected-realm/999999"}})
    :next();
  next=()=>market(Date.now());
  assert.equal((await run()).offers.length,1);
  for(const [response,error] of [
    [()=>new Response(null,{status:429}),/market_rate_limited/],
    [()=>new Response(null,{status:503}),/market_unavailable/],
    [()=>market(Date.now()-3*3600000),/market_stale/],
    [()=>{throw new TypeError("disconnected");},/disconnected/]
  ]){
    next=response;
    await assert.rejects(run(),error);
  }
  next=()=>market(Date.now());
  assert.equal((await run()).offers.length,1);
} finally { globalThis.fetch=original; }

// A disconnected reader must discover the same job. A rejected task must
// release the next slot even if an earlier HTTP response was lost.
const store=createGearFarmJobStore();
let finish;
const a=store.enqueue("first",()=>new Promise(resolve=>{finish=resolve;}));
const b=store.enqueue("second",async()=>{throw Error("market_unavailable")});
const c=store.enqueue("third",async()=>({activities:[],coverage:{}}));
assert.equal(store.get("first",a.id).status,"running");
assert.equal(store.get("second",a.id),null);
finish({activities:[],coverage:{}});
await delay(5);
assert.equal(store.get("first",a.id).status,"completed");
assert.equal(store.get("second",b.id).error,"market_unavailable");
assert.equal(store.get("third",c.id).status,"completed");
console.log("PASS Blizzard 429, 503, stale snapshot, disconnect, fresh retry and queue recovery");
