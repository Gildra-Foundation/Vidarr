import {test} from "node:test";
import assert from "node:assert/strict";
import {auctionEffectGroups,stableAuctionReceiptOrder} from "../../../lib/wow/auctionGearEffects.ts";

test("Stable receipt proof uses raw UTF-16 including prefixes, delimiters and repeated ids",()=>{
  for (const [ids,ok] of [
    [[],true],[["a","ab"],false],[["ac","a","b"],false],[["a|b"],false],
    [["a","a"],false],[["9:","19:","0:"],true],[["я","ю","Ы","Z","💍"],true],
    [["💍","💍x"],false],[["\ud83d","💍"],false],[["x",""],false],
  ]) assert.equal(stableAuctionReceiptOrder(ids.map(id=>({id}))),ok);
});

test("Grouping never merges slots and preserves offer order and first-seen group order",()=>{
  for(let n=0;n<160;n++){
    const slots=["b","a","c","empty",...(n%2?["a"]:[])];
    const items=Array.from({length:n},(_,i)=>({id:i,candidate:{slotType:"bcad"[i%4]},key:"v"+(i*i%15)}));
    const actual=auctionEffectGroups(items,slots,o=>o.key);
    const expected=slots.map(slot=>{
      const offers=items.filter(o=>o.candidate.slotType===slot);
      return Array.from(new Set(offers.map(o=>o.key)),key=>({options:offers.filter(o=>o.key===key)}));
    });
    assert.deepEqual(actual,expected);
  }
});
