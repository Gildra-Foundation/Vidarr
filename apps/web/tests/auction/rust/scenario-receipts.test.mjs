import test from "node:test";
import assert from "node:assert/strict";
import { auctionEnhancementScenarioFinalists } from "../../../lib/wow/auctionGearEnhancementStage.ts";

test("Scenario winners include noisy requested leaders, gain per gold and confirmed DPS in stable key order",()=>{
  let seed=8147;
  const rand=n=>(seed=(1664525*seed+1013904223)>>>0)%n;
  for(let trial=0;trial<250;trial++){
    const rows=Array.from({length:rand(20)},(_,label)=>({
      label,configuration:{key:String.fromCharCode(65+rand(8)),totalCopper:rand(5)},
      comparison:{deltaDps:rand(9)-3,uncertainty:{significant:rand(7)>2}}
    }));
    const best=(set,value)=>[...set].sort((a,b)=>{
      const x=a.comparison.deltaDps,y=b.comparison.deltaDps;
      const p=a.configuration.totalCopper,q=b.configuration.totalCopper;
      return (value&&x>0&&y>0?p/x-q/y:0)||y-x||p-q||a.configuration.key.localeCompare(b.configuration.key);
    })[0];
    const confirmed=rows.filter(r=>r.comparison.deltaDps>0&&r.comparison.uncertainty.significant);
    for(const objective of ["dps","value"]){
      const picks=[best(rows,objective==="value"),best(confirmed,true),best(confirmed,false)];
      const expected=[...new Map(picks.filter(Boolean).map(r=>[r.configuration.key,r])).values()];
      assert.deepEqual(auctionEnhancementScenarioFinalists(rows,objective),expected);
    }
  }
});
