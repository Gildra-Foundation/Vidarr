// Feed a controlled two-offer market into the real planner. Only the planner
// decides which measurements to request. The worker uses the private snapshot.
import assert from "node:assert/strict";
import {nativeGearSimulationMeasurement} from "../lib/wow/gearSimulation.ts";
import {assembleAuctionGear} from "../lib/wow/auctionGearPlanner.ts";

export async function verifySelection({base,candidates,run}){
  const options=candidates.map(({gearChanges:[neck]},index)=>({
    id:String(index+1)+":NECK",auctionId:index+1,quantity:1,costCopper:10000,
    customization:{gemIds:neck.gemIds},variantKey:"base",
    candidate:{
      entityId:"qa-"+neck.itemId,itemId:neck.itemId,slotType:"NECK",name:"QA neck",
      itemClassId:4,itemSubclassId:0,inventoryType:2,itemLevel:344,
      constraints:{requiredLevel:1,uniqueEquipped:false},eligible:true,rejectionReasons:[],
      compatibility:{specId:72,method:"specialization",itemClassId:4,itemSubclassId:0},
      variants:[{key:"base",itemLevel:344,contextId:0,bonusIds:neck.bonusIds}],
    },
  }));
  const measurements=new Map();
  async function search(preciseSingleCards,objective="dps",priceB=10000){
    const observed=new Map();
    const measure=precision=>async selected=>{
      assert.ok(selected.length<=1);
      const option=selected[0];
      const id=option?.auctionId??0;
      const candidate=option?candidates[id-1]:{};
      if(option)assert.deepEqual(option.customization.gemIds,candidate.gearChanges[0].gemIds);
      const key=precision+":"+id;
      assert.ok(!observed.has(key),"duplicate measurement "+key);
      if(!measurements.has(key)){
        const sample=await run({...base,...candidate,precision},id===0&&precision==="auction-candidate");
        measurements.set(key,nativeGearSimulationMeasurement(sample));
      }
      const result=measurements.get(key);
      observed.set(key,result.dps);
      return result;
    };
    const input={
      searchId:"qa-selection",objective,budgetCopper:priceB,selectedSlots:["NECK"],
      preciseSingleCards,options:[options[0],{...options[1],costCopper:priceB}],loadout:[],specId:72,market:{sourceUpdatedAt:new Date().toISOString()},
      signal:AbortSignal.timeout(90000),simulate:measure("auction-candidate"),
      recheckEquipment:measure("auction-finalist"),simulationConcurrency:1,maxNewSimulations:2,
      reuseAppliedStats:true,groupCraftedEquipment:true,bareEquipmentProofs:true,
    };
    let checkpoint,result;
    for(let turn=0;turn<8;turn++){
      const step=await assembleAuctionGear({...input,checkpoint});
      result=step.result;
      if(result.exhaustiveComplete)break;
      // Force a real checkpoint serialization across the precision boundary.
      checkpoint=JSON.parse(JSON.stringify(step.checkpoint));
    }
    assert.ok(checkpoint);
    assert.ok(result.exhaustiveComplete);
    const scores=precision=>[0,1,2].map(id=>observed.get(precision+":"+id));
    const screen=scores("auction-candidate"),final=scores("auction-finalist");
    assert.ok(final.every(Number.isFinite));
    if(!preciseSingleCards)assert.ok(screen.every(Number.isFinite));
    const winner=values=>values.indexOf(Math.max(...values));
    const prices=[0,10000,priceB];
    const value=winner(final.map((dps,i)=>i?(dps-final[0])/prices[i]:0));
    console.log("Planner baseline/A/B",preciseSingleCards?"direct":"screen",screen,final,
      "prices",prices.slice(1),"DPS",result.bestDpsConfirmed?.purchases[0]?.auctionId,
      "value",result.bestValueConfirmed?.purchases[0]?.auctionId);
    assert.equal(result.bestDpsConfirmed?.purchases[0]?.auctionId,winner(final));
    assert.equal(result.bestValueConfirmed?.purchases[0]?.auctionId,value);
    assert.equal(result.bestConfirmed?.purchases[0]?.auctionId,objective==="value"?value:winner(final));
    if(priceB===30000)assert.notEqual(value,winner(final));
    assert.equal(result.purchases[0]?.auctionId??0,winner(final));
    assert.equal(result.spentCopper,prices[winner(final)]);
    assert.ok(result.spentCopper<=input.budgetCopper);
    if(preciseSingleCards)return final;
    assert.notEqual(Math.sign(screen[1]-screen[2]),Math.sign(final[1]-final[2]),
      "Expected the pinned Fury fixture to reverse the order of its gem sets");
    return final;
  }
  const verified=await search(false);
  assert.deepEqual(await search(true),verified);
  for(const objective of ["dps","value"]){
    assert.deepEqual(await search(true,objective,30000),verified);
  }
  assert.equal(measurements.size,6);
}
