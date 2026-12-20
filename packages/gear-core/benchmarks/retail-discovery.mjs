/** Pass a checkout, the saved public auctions.json.gz and optionally the
 * control signature. Never pass a live market to paired measurements. */
import {readFileSync} from "node:fs";
import {gunzipSync} from "node:zlib";
import {resolve} from "node:path";
import {createHash} from "node:crypto";
import assert from "node:assert/strict";
const [, ,root,file,expected] = process.argv;
const modulePath=name=>resolve(root,"apps/web/lib/wow/"+name+".ts");
const {parseAuctionOffers}=await import(modulePath("auctionMarket"));
const {createAuctionGearDiscovery,refreshAuctionGearDiscovery}=await import(modulePath("auctionGearDiscovery"));
const source=JSON.parse(gunzipSync(readFileSync(file)));
const market={offers:parseAuctionOffers(source),id:"frozen-eu1925"};
const rows=[];
let signature;
for(let i=0;i<16;i++){
  const t0=performance.now();
  const state=createAuctionGearDiscovery(market,100_000_000);
  const t1=performance.now();
  refreshAuctionGearDiscovery(state,market);
  const t2=performance.now();
  const digest=createHash("sha256").update(JSON.stringify([state.itemIds,[...state.itemVariants],
    [...state.offers].map(([key,lots])=>[key,lots.map(o=>o.auctionId)]),[...state.unsupportedLotsByItem],state.affordableLots])).digest("hex");
  signature??=digest;
  assert.equal(digest,expected||signature);
  if(i>=3)rows.push({index:t1-t0,reuse:t2-t1});
  if(!i)console.log(JSON.stringify({raw:source.auctions.length,buyouts:market.offers.length,affordable:state.affordableLots,
    items:state.itemIds.length,variants:state.offers.size,signature}));
}
const median=key=>Number(rows.map(r=>r[key]).sort((a,b)=>a-b)[6].toFixed(3));
console.log(JSON.stringify({trials:rows.length,indexMs:median("index"),reuseMs:median("reuse")}));
