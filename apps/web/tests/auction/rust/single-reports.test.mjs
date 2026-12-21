import test from "node:test";
import assert from "node:assert/strict";
import { gearNumbers } from "../../../lib/wow/auctionGearCore.ts";

test("Individual results use stable price and gain order, and the same confidence as single comparisons",()=>{
  let seed=3081;
  const rand=n=>(seed=(1664525*seed+1013904223)>>>0)%n;
  const base=[100,2,95];
  for(let trial=0;trial<120;trial++){
    const offers=Array.from({length:rand(60)},(_,i)=>({i,price:rand(9),state:rand(4),dps:90+rand(21),error:rand(5),level:90+rand(10)}));
    const input=Float64Array.from(offers.flatMap(r=>[r.price,r.state,r.dps,r.error,r.level]));
    const gain=r=>r.state===3?r.dps-base[0]:-Infinity;
    const expected=offers.sort((a,b)=>a.price-b.price||gain(b)-gain(a)).flatMap(r=>{
      const comparison=r.state===3?[...gearNumbers(17,Float64Array.from([...base,r.dps,r.error,r.level]),[],6)]:[0,0,0,0,0,0];
      return [r.i,r.state!==3?r.state:!comparison[5]?2:comparison[0]>0?3:4,...comparison];
    });
    assert.deepEqual([...gearNumbers(80,input,base,offers.length*8)],expected);
  }
  assert.deepEqual([...gearNumbers(80,Float64Array.of(1,3,NaN,0,90),base,8)],[]);
});

test("Only the two strongest individually measured and upgradeable options are proposed when no bare set wins",async()=>{
  const { singleEnhancementProposals } = await import("../../../lib/wow/auctionGearPlanner.ts");
  const offers = ["b","c","a","broken","pair","unknown"].map(id=>({id,variantKey:"v",candidate:{variants:[
    {key:"other",resolution:{enhancements:{status:"verified"}}},
    {key:"v",resolution:{enhancements:{status:id==="broken"?"unverified":"verified"}}},
  ]}}));
  const index = new Map(offers.map(o=>[o.id,o]));
  const items = offers.map(({id},i)=>({optionId:id,evaluation:id==="pair"?"requires_combination":"not_upgrade",
    comparison:id==="unknown"?null:{candidateDps:[900,950,900,1100,1200][i]}}));
  assert.deepEqual(singleEnhancementProposals(items,index).map(o=>o.id),["c","a"]);
  assert.deepEqual(singleEnhancementProposals(items.slice(3),index),[]);
});

test("A later equal runner-up never changes the stable nomination at the two-item boundary",()=>{
  assert.deepEqual([...gearNumbers(84,Float64Array.of(950,900,900),[],2)],[0,1]);
  assert.deepEqual([...gearNumbers(84,Float64Array.of(950,950,950),[],2)],[0,1]);
});
