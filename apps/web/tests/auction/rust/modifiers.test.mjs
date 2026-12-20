import {test} from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {auctionMissiveComparison,auctionNativeItemOptions,supportedAuctionModifiers,verifiedAuctionDropCurve} from "../../../lib/wow/gearItemModifiers.ts";

test("Pinned parser projections and untrusted modifiers match the original wire forms",()=>{
  const h=createHash("sha256");
  for (const mods of [[],[{type:29,value:36},{type:30,value:32}],[{type:38,value:0}],[{type:9,value:90},{type:28,value:61}],
    [{type:64,value:56},{type:28,value:61}],[{type:29,value:36},{type:29,value:36}],[{type:9,value:91}],[{type:51,value:1}],
    [{type:28,value:0}],[{type:9,value:"90"}],[{type:38,value:-1}],[{type:9,value:90}],[{type:999,value:1}]]){
    for (const contextId of [undefined,0,500,10001,-1,"5"]) for(const engine of ["SimC · 18428cd","unverified"]) {
      for (const bonusIds of [[8791,10395],[8795,10833,10832],[5],[8790,8790],[8791,0]]){
        const o={contextId,bonusIds,modifiers:mods};
        const results=[supportedAuctionModifiers(mods),auctionMissiveComparison(o,"NECK",engine),auctionMissiveComparison(o,"CHEST",engine,true)];
        for(const curve of [undefined,[90,61,111],[90,0,111],[90,61,-1],[90,61,17,1]]) {
          results.push(verifiedAuctionDropCurve(mods,curve));
          for(const bare of [false,true]) results.push(auctionNativeItemOptions(o,engine,bare,[61,16],curve));
        }
        h.update(JSON.stringify(results));
      }
    }
  }
  assert.equal(h.digest("hex"),"fdc4344d67a146de1c288bcf22dcac0001690e9dfa1f4a1840399d82381461de");
});
