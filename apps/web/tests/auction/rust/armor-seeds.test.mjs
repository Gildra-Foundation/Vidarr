import test from "node:test";
import assert from "node:assert/strict";
import { marketArmorSeeds } from "../../../lib/wow/auctionGearMarketFinal.ts";
import { auctionPlanLoadout } from "../../../lib/wow/auctionGearPlanner.ts";

test("Armor seeding respects restricted slots, duplicate categories, remaining budget and score ties",()=>{
  let seed=846;
  const rand=n=>(seed=(1664525*seed+1013904223)>>>0)%n;
  const slots=["HEAD","NECK","SHOULDER","CHEST","WAIST","LEGS","FEET","WRIST","HANDS","BACK","FINGER_1"];
  for(let trial=0;trial<130;trial++){
    const ctx={currentBySlot:new Map(slots.map(s=>[s,{itemLevel:100}])),specId:72,
      loadout:[{slotType:"NECK",itemId:15,limitCategoryId:2,limitQuantity:1}],
      input:{budgetCopper:rand(60),selectedSlots:slots.slice(0,8+rand(4))}};
    const offers=Array.from({length:rand(90)},(_,i)=>({id:String(i),variantKey:"v",costCopper:rand(20),
      candidate:{slotType:slots[rand(slots.length)],itemId:i+20,variants:[{key:"v",itemLevel:95+rand(18)}],
        constraints:{limitCategoryId:1+rand(8),limitQuantity:1}}}));
    const reference=byCost=>{
      const score=o=>(o.candidate.variants[0].itemLevel-100)/(byCost?Math.sqrt(o.costCopper):1);
      const ranked=offers.filter(o=>!["NECK","FINGER_1"].includes(o.candidate.slotType)&&o.costCopper>0&&score(o)>0)
        .sort((a,b)=>score(b)-score(a)||a.costCopper-b.costCopper||a.id.localeCompare(b.id));
      const chosen=[];
      let left=ctx.input.budgetCopper;
      for(const row of ranked){
        if(row.costCopper>left)continue;
        try{auctionPlanLoadout(ctx.loadout,[...chosen,row],ctx.specId,ctx.input.selectedSlots);}
        catch{continue;}
        chosen.push(row);left-=row.costCopper;
      }
      return chosen.map(o=>o.id);
    };
    assert.deepEqual(marketArmorSeeds(ctx,offers).map(set=>set.map(o=>o.id)),[reference(false),reference(true)]);
  }
});
