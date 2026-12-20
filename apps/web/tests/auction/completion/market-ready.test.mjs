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
