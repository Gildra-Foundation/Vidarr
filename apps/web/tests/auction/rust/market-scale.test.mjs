import { test } from "node:test";
import assert from "node:assert/strict";
import { gearMarketIndex, prepareGearMarket } from "../../../lib/wow/auctionGearCore.ts";

// The large run is opt-in. The same oracle runs in the regular auction suite.
const lots = Number(process.env.GEAR_SCALE_LOTS ?? 12000);
assert.ok(Number.isSafeInteger(lots) && lots > 0);
for (const distinct of new Set([Math.min(lots, 2000), lots])) {
  test(`all ${lots} offers survive projection with ${distinct} potential variants`, () => {
    const offers = Array.from({length: lots}, (_, i) => {
      const variant = i % distinct;
      const bonusIds = [1000 + Math.floor(variant / 1000), 77];
      return {
        itemId: 10000 + variant % 1000, auctionId: i + 1, quantity: i % 4 + 1,
        contextId: 13, buyoutCopper: 100 + i % 17,
        bonusIds: i % 3 ? bonusIds : bonusIds.reverse(),
        modifiers: [{type: i % 41 ? 9 : 71, value: 90}],
      };
    });
    function check(budget) {
      const started = performance.now();
      const index = gearMarketIndex(offers, budget);
      const elapsed = performance.now() - started;
      const groups = new Map(), ids = new Set();
      let over = 0, rejected = 0, accepted = 0;
      for (let i = 0; i < lots; i++) {
        const variant = i % distinct;
        if (100 + i % 17 > budget) {
          over++;
          assert.equal(index[i + 1], 0);
          continue;
        }
        ids.add(10000 + variant % 1000);
        if (i % 41 === 0) {
          rejected++;
          assert.equal(index[i + 1], -1);
        } else {
          accepted++;
          if (!groups.has(variant)) groups.set(variant, groups.size + 1);
          assert.equal(index[i + 1], groups.get(variant));
        }
      }
      assert.equal(index[0], accepted + rejected);
      assert.equal(index[0] + over, lots);
      assert.deepEqual([...index.subarray(lots+1)], [...ids].sort((a,b) => a-b));
      return {budget, accepted, rejected, over, groups: groups.size, ms: +elapsed.toFixed(2)};
    }
    const cold = check(116);
    prepareGearMarket(offers);
    const warm = [100, 107, 116, 99].map(check);
    if (process.env.GEAR_SCALE_LOTS) console.log(JSON.stringify({lots, distinct, cold, warm, maxRSSKiB: process.resourceUsage().maxRSS}));
  });
}
