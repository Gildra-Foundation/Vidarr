import {test} from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {enhancementOrder,enhancementShortlist} from "../../../lib/wow/auctionEnhancementOrder.ts";

test("Weighted progress preserves every full choice and the original preview including unknowns",()=>{
  const digest=createHash("sha256");
  for(let n=0;n<64;n++){
    const slots=Array.from({length:3+n%9},(_,i)=>({slotType:i%2?"FINGER_1":"FINGER_2"}));
    const axes=slots.map((_,slot)=>{
      const ids=slot%2?[8020,7995,7965,8023,7329,7331,6547,99999]:
        [240855,240864,240858,240860,240887,240898,115811,115807,99999];
      return [null,...ids].map((id,i)=>({slot,socket:slot%2?null:0,retained:false,
        enhancement:id?{simulationId:id,kind:slot%2?"enchant":"gem",consumableItemId:100+i}:null}));
    });
    const predictor=([c,h,m,v])=>1000+c+(h*n%20)+Math.min(14,m)+v;
    const cost=(sku,count)=>count>2+n%4?null:((sku+n)%9+1)*count+3*count*(count-1);
    const budget=n*3;
    for(const mode of [true,false]){
      const order=enhancementOrder(axes,slots,predictor,cost,budget,mode);
      if(order)order.forEach((xs,i)=>assert.deepEqual([...xs].sort((a,b)=>a-b),axes[i].map((_,i)=>i)));
      digest.update(JSON.stringify(order??null));
    }
    const shortlist=enhancementShortlist(axes,slots,predictor,cost,budget);
    assert.ok(shortlist.every(axis=>axis.some(row=>row.enhancement?.simulationId===99999)));
    digest.update(JSON.stringify(shortlist.map((rows,i)=>rows.map(row=>axes[i].indexOf(row)))));
  }
  assert.equal(digest.digest("hex"),"54b1017bce30cb5c3312d0b61ff914267d5cb309618069fbe3376cb7bf3c894a");
});
