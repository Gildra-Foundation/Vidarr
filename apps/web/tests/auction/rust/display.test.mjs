import test from "node:test";
import assert from "node:assert/strict";
import { recommendedAuctionGearResult,auctionGearLoadoutComparison } from "../../../lib/wow/auctionGearResult.ts";

function original(rows,objective) {
  const verified=rows.find(r=>r.verifiedFor?.includes(objective));
  if(verified)return verified;
  if(objective==="value"){
    const value=rows.find(r=>r.preferredValueFinalist&&r.significant&&r.totalCopper!==null);
    if(value)return value;
  }
  const tied=rows.find(r=>r.preferredFinalist&&r.totalCopper!==null);
  if(objective==="dps"&&tied&&(tied.significant||!rows.some(r=>r.significant)))return tied;
  const significant=rows.filter(r=>r.significant);
  const items=significant.filter(r=>r.kind==="items");
  const priced=significant.filter(r=>r.totalCopper!==null&&!significant.some(other=>other.key===r.unresolvedCheaperKey));
  const active=priced.length?priced:objective==="value"&&items.length?items:significant.length?significant:rows;
  const price=r=>r.kind==="items"?r.itemsCopper:r.totalCopper;
  const gain=r=>r.comparison.deltaDps;
  return [...active].sort((a,b)=>{
    if(objective==="value"&&price(a)!==null&&price(b)!==null&&gain(a)>0&&gain(b)>0){
      const difference=price(a)/gain(a)-price(b)/gain(b);
      if(difference)return difference;
    }
    return gain(b)-gain(a)||Number(b.fullyEnhanced)-Number(a.fullyEnhanced)||a.itemsCopper-b.itemsCopper;
  })[0];
}

test("The public card and paid comparison use the same verified objectives, partial prices and cheaper ties",()=>{
  let seed=127;
  const rand=n=>(seed=(1664525*seed+1013904223)>>>0)%n;
  for(let trial=0;trial<500;trial++){
    const rows=Array.from({length:rand(14)},(_,i)=>{
      const deltaDps=rand(16)-4, itemsCopper=rand(15), kind=rand(3)?"enhanced":"items";
      const significant=deltaDps>0&&rand(6)>1;
      return {key:String(i),kind,comparison:{deltaDps},itemsCopper,significant,
        totalCopper:rand(5)?itemsCopper+(kind==="items"?0:rand(10)):null,fullyEnhanced:!!rand(2),
        purchases:[{slotType:"HEAD",itemId:i+1,variantKey:"canonical"}],
        verifiedFor:rand(20)===0?["value"]:rand(20)===0?["dps"]:undefined,
        preferredValueFinalist:rand(9)===0,preferredFinalist:rand(7)===0,unresolvedCheaperKey:rand(7)===0?"0":undefined};
    });
    for(const objective of ["dps","value"])assert.equal(recommendedAuctionGearResult(rows,objective),original(rows,objective));
    const pool=rows.some(r=>r.verifiedFor?.length)?rows:rows.filter(r=>r.significant&&r.totalCopper!==null);
    const value=original(pool,"value"),dps=original(pool,"dps");
    const show=value?.significant&&dps?.significant&&dps.comparison.deltaDps>value.comparison.deltaDps;
    assert.deepEqual(auctionGearLoadoutComparison(rows),show?{value,dps}:null);
  }
});

test("A serialized assembly carries both Rust decisions to the browser without requiring a second kernel",async()=>{
  const { auctionGearResults,withAuctionGearDisplay }=await import("../../../lib/wow/auctionGearResult.ts");
  const plan=(id,spentCopper,deltaDps)=>({spentCopper,comparison:{deltaDps,uncertainty:{significant:true}},
    purchases:[{auctionId:id,itemId:id,slotType:"HEAD",variantKey:"exact"}],removedSlots:[]});
  const assembly={...plan(1,100,150),bestValueConfirmed:plan(2,10,75),budgetCopper:100,enhancementMode:"equipment"};
  const result=JSON.parse(JSON.stringify(withAuctionGearDisplay(assembly)));
  assert.equal(assembly.displayRanks,undefined);
  assert.deepEqual(result.displayRanks,[1,0,1,0]);
  const saved=process.env.GILDRA_GEAR_WASM;
  delete process.env.GILDRA_GEAR_WASM;
  try {
    const rows=auctionGearResults(result);
    assert.equal(recommendedAuctionGearResult(rows,"value").itemsCopper,10);
    assert.equal(recommendedAuctionGearResult(rows,"dps").itemsCopper,100);
    assert.deepEqual(auctionGearLoadoutComparison(rows),{value:rows[0],dps:rows[1]});
  } finally {process.env.GILDRA_GEAR_WASM=saved;}
});
