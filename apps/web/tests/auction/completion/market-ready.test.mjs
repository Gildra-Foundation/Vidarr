import assert from "node:assert/strict";
import test from "node:test";
import { gearMarketIndex, prepareGearMarket } from "../../../lib/wow/auctionGearCore.ts";

test("prepared prices preserve exact Rust groups, affordable counts and sorted IDs at every cut", () => {
  for (const n of [0,1,7,251,739]) {
    const rows = Array.from({length:n}, (_, i) => ({
      auctionId:i+1, itemId:1+i%19, contextId:i%3, buyoutCopper:1+(i*29)%71,
      bonusIds:i%2 ? [1,2] : [2,1], quantity:1, modifiers:i%11 ? [] : [{type:99999,value:4}],
    }));
    const baseline = rows.slice();
    prepareGearMarket(rows);
    for (let budget=0;budget<=72;budget++) {
      assert.deepEqual(gearMarketIndex(rows,budget),gearMarketIndex(baseline,budget));
    }
  }
});

import { mkdtemp, readdir, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { gunzipSync } from "node:zlib";
import { getCharacterAuctionMarket } from "../../../lib/wow/auctionMarketProvider.ts";
import { createMarketWatch, readPublicMarket, savePublicMarket } from "../../../lib/wow/auctionMarketCache.ts";

test("one background refresh, hot keys only, no renewal by the timer", async () => {
  let now=0, calls=0;
  const w=createMarketWatch(()=>now);
  const poll=async()=>{calls++;await w.tick();};
  for(let i=0;i<6;i++) w.visit("gear:"+i,poll);
  await w.tick();
  assert.equal(calls,0);
  now=240_000;
  for(let i=0;i<8;i++) await w.tick();
  assert.equal(calls,4);
  now=1800_001;
  await w.tick();
  assert.equal(calls,4);
  assert.equal(w.size(),0);
});

test("cold, warm and disk restores use one public quote, forced revalidation wins races", async t => {
  const dir=await mkdtemp(join(tmpdir(),"market-"));
  const old=process.env.GILDRA_AUCTION_STATE_DIR, orig=globalThis.fetch;
  process.env.GILDRA_AUCTION_STATE_DIR=dir;
  t.after(async()=>{
    globalThis.fetch=orig;
    if(old===undefined)delete process.env.GILDRA_AUCTION_STATE_DIR;
    else process.env.GILDRA_AUCTION_STATE_DIR=old;
    await rm(dir,{recursive:true,force:true});
  });
  const stamp=new Date(Date.now()-1000000).toUTCString();
  const character={region:"eu",realm:{slug:"test"}};
  let calls=0;
  globalThis.fetch=async (url,options)=>{
    if(url.includes("/realm/"))return Response.json({connected_realm:{href:"https://eu.api.blizzard.com/data/wow/connected-realm/127"}});
    calls++;
    if(calls===2) {
      assert.equal(options.headers["If-Modified-Since"],stamp);
      return new Response(null,{status:304});
    }
    return Response.json({auctions:[{id:5,item:{id:110},buyout:calls===1?950:700,quantity:1},
      {id:6,item:{id:111},quantity:1,bid:120},
      {id:7,item:{id:112,pet_species_id:43},quantity:1,bid:50},
      {id:8,item:{id:113,pet_species_id:44},quantity:1,buyout:80}]},{headers:{"last-modified":stamp}});
  };
  const load=(refresh=false)=>getCharacterAuctionMarket(character,"private-secret",{refresh});
  const first=await load();
  assert.equal(first.byAuctionId.get(5).buyoutCopper,950);
  assert.deepEqual(first.intake,{total:4,battlePets:2,bidOnly:1});
  assert.equal(first.offers.length,1);
  assert.equal((await load()).offers,first.offers);
  const reset=()=>globalThis.__gildraAuctionMarkets.clear();
  reset();
  assert.equal((await load()).id,first.id);
  assert.equal(calls,1);
  reset();
  const [,b]=await Promise.all([load(),load(true)]);
  assert.equal(calls,2);
  assert.equal(b.id,first.id);
  assert.deepEqual(b.intake,first.intake);
  assert.equal(b.sourceUpdatedAt,stamp);
  const files=await readdir(join(dir,"public-markets"));
  assert.equal(files.length,1);
  const path=join(dir,"public-markets",files[0]);
  assert(!gunzipSync(await readFile(path)).toString().includes("private-secret"));
  await writeFile(path,"corrupt");
  reset();
  const updated=await load();
  assert.equal(calls,3);
  assert.notEqual(updated.id,first.id);
  assert.equal(updated.byAuctionId.get(5).buyoutCopper,700);
  await savePublicMarket("gear:eu:88",{...updated,sourceUpdatedAt:"2001-01-01"});
  assert.equal(await readPublicMarket("gear:eu:88"),undefined);
  assert.equal(await readPublicMarket("gear:eu:1270"),undefined);
});
