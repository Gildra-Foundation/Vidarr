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

test("Prepared equipment checks raw unique conflicts, reuses the table and keeps results isolated",async()=>{
  const {preparedEquipment} = await import("../../../lib/wow/gearCompatibility.ts");
  const ring=(slotType,itemId)=>({slotType,itemId,uniqueEquipped:true,inventoryType:11,itemSubclassId:0});
  const entries = [ring("FINGER_1",1),ring("FINGER_2",2)];
  const slots = entries.map(o=>o.slotType);
  const resolve = preparedEquipment([], entries, 72, slots,[{slot:{type:"FINGER_2"},item:{id:1}}]);
  const original = Float64Array.prototype.set;
  let uploads = 0;
  try {
    Float64Array.prototype.set = function (data, pos) {
      if (data.length === 4+2+2*8) uploads++;
      return original.call(this,data,pos);
    };
    assert.deepEqual(resolve([]).loadout,[]);
    assert.equal(resolve.compatible([0]),false);
    assert.equal(resolve.compatible([0,1]),true);
    assert.equal(resolve.compatible([0,0]),false);
    assert.throws(()=>resolve([0]),/unique_equipped_conflict/);
    resolve([0,1]).loadout[0].itemId=999;
    assert.deepEqual(resolve([0,1]).loadout,entries);
    assert.equal(uploads,1);
  } finally { Float64Array.prototype.set=original; }
});

test("Prepared and oversized markets enforce identical unique-equipped and selection rules", async () => {
  const {equipmentChecks} = await import("../../../lib/wow/gearCompatibility.ts");
  const ring = (slotType,itemId) => ({slotType,itemId,uniqueEquipped:true,inventoryType:11,itemSubclassId:0});
  for (const n of [0,20_000]) {
    const choices = [ring("FINGER_1",1),ring("FINGER_2",2),...Array(n).fill(ring("FINGER_2",3))];
    const check = equipmentChecks([ring("FINGER_2",1)], choices, 72, ["FINGER_1","FINGER_2"]);
    assert.equal(check([1]),false);
    assert.equal(check([1,2]),true);
    assert.equal(check([2,2]),false);
  }
});

test("Only groups with competing receipts upload tie-break strings", () => {
  const item = (id,auctionId) => ({id,auctionId,candidate:{itemId:auctionId},costCopper:12});
  const single=item("x".repeat(3000),1), first=item("a",2), last=item("b",3);
  const original=Float64Array.prototype.set;
  let longest=0;
  try {
    Float64Array.prototype.set=function(data,pos) {
      longest=Math.max(longest,data.length);
      return original.call(this,data,pos);
    };
    assert.deepEqual(gearTraversal([[{options:[single]},{options:[last,first]}]],50).cheapest,[single,first]);
    assert.equal(longest,14);
  } finally { Float64Array.prototype.set=original; }
});
