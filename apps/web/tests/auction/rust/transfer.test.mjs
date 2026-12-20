import { test } from "node:test";
import assert from "node:assert/strict";
import { gearTraversal, rankGear } from "../../../lib/wow/auctionGearCore.ts";

test("Two concurrent traversals upload prices once and isolate equal-shaped markets", {
  skip: !process.env.GILDRA_GEAR_WASM,
}, () => {
  const size = 4096;
  function market(price) {
    const groups = Array.from({length:size}, (_,i) => ({
      options:[{auctionId:i+1,candidate:{itemId:i+1},costCopper:price}],
    }));
    return gearTraversal([groups], 100, g=>g.options[0]);
  }
  const original = Float64Array.prototype.set;
  let uploads = 0;
  try {
    Float64Array.prototype.set = function (data, pos) {
      if (data.length === size*2+2) uploads++;
      return original.call(this,data,pos);
    };
    const left = market(100), right = market(101);
    for (let cursor=1;cursor<size;cursor+=150) {
      assert.equal(left.decision([cursor]),-1);
      assert.equal(right.decision([cursor]),0);
      if (cursor === 1) rankGear(Array.from({length:40000}, (_,i)=>i), i=>i);
    }
    assert.equal(uploads,2);
    // Expel older entries. An existing cursor still belongs to the original market.
    for (let i=0;i<10;i++) assert.equal(market(100+i).decision([1]), i ? 0 : -1);
    assert.equal(left.decision([300]),-1);
    assert.equal(right.decision([300]),0);
  } finally { Float64Array.prototype.set=original; }
});
