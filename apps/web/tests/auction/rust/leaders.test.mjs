import {test} from "node:test";
import assert from "node:assert/strict";
import {compareGearSimulationResults} from "../../../lib/wow/gearSimulation.ts";
import {observeAuctionEquipment} from "../../../lib/wow/auctionGearPlanner.ts";

const score=(dps,dpsError=0)=>({dps,dpsError,confidence:95,iterations:100});
test("Confidence margins match the original operation order at strict boundaries",()=>{
  for (let i=0;i<1000;i++) {
    const a=score(100, i%25/7), b=score(100+i/43, (i%37)/13);
    const m=1.96*Math.hypot(a.dpsError,b.dpsError);
    const result=compareGearSimulationResults(a,b);
    assert.deepEqual(result.uncertainty,{marginDps:Math.ceil(m),marginPercent:m/a.dps*100,significant:Math.abs(b.dps-a.dps)>m});
  }
  for(const [delta,significant] of [[48,false],[49,false],[50,true]]) {
    assert.equal(compareGearSimulationResults(score(100,15),score(100+delta,20)).uncertainty.significant,significant);
  }
});
test("DPS and value retain separate confirmed winners, even on ties",()=>{
  const base=score(100);
  const leaders={baseline:base,best:{simulation:base,optionIds:[]}};
  const offers=new Map();
  for(const [id,dps,costCopper,error] of [["p",108,20,0],["v",102,2,0],["b",108,19,0],["a",108,19,0],["x",110,1,6]]){
    const row={id,costCopper,quantity:1,auctionId:offers.size+1,candidate:{slotType:"NECK",itemId:3},variantKey:"base"};
    offers.set(id,row);
    observeAuctionEquipment(leaders,[row],score(dps,error),prior=>prior.optionIds.map(k=>offers.get(k)),"value");
  }
  assert.deepEqual(leaders.best.optionIds,["x"]);
  assert.deepEqual(leaders.bestDpsConfirmed?.optionIds,["a"]);
  assert.deepEqual(leaders.bestValueConfirmed?.optionIds,["v"]);
  assert.deepEqual(leaders.bestConfirmed?.optionIds,["v"]);
});
