import {test} from "node:test";
import assert from "node:assert/strict";
import {gearNumbers} from "../../../lib/wow/auctionGearCore.ts";

test("Public ranking tests every tie against the peak and preserves both verified objectives",()=>{
  let seed=414021,controls=0;
  const rand=n=>(seed=(1664525*seed+1013904223)>>>0)%n;
  for(let trial=0;trial<100;trial++){
    const rows=Array.from({length:3+rand(15)},(_,i)=>{
      const dps=991+rand(42),error=rand(7),cost=rand(8);
      return {i,dps,error,cost,confirmed:dps-1000>1.96*Math.hypot(1,error)};
    });
    const data=new Float64Array(rows.flatMap(r=>[r.dps,r.error,r.cost,r.i,Number(r.confirmed)]));
    for (const value of [false,true]) for (const full of [false,true]) {
      const confirmed=(a,b)=>Number(b.confirmed)-Number(a.confirmed);
      const measured=(a,b)=>b.dps-a.dps||a.cost-b.cost||a.i-b.i;
      const price=(a,b)=>a.cost/(a.dps-1000)-b.cost/(b.dps-1000)||measured(a,b);
      const refined=rows.slice(full?0:2).reverse(),ranked=[...refined].sort(measured),peak=ranked[0];
      const ties=ranked.filter(x=>peak.dps-x.dps<=1.96*Math.hypot(x.error,peak.error));
      const preferred=[...ties].sort((a,b)=>confirmed(a,b)||a.cost-b.cost||measured(a,b))[0];
      const premium=r=>Number(ties.includes(r)&&r.cost>preferred.cost);
      const order=[...rows].sort((a,b)=>confirmed(a,b)||premium(a)-premium(b)||
        (value&&a.confirmed&&b.confirmed?price(a,b):
          Number(b===preferred)-Number(a===preferred)||b.dps-a.dps||a.cost-b.cost));
      const dps=preferred.confirmed?preferred:ranked.find(r=>r.confirmed)??preferred;
      const gold=refined.filter(r=>r.confirmed&&!premium(r)).sort(price)[0];
      const visible=new Set([dps,order[0],peak,preferred,ranked[1],ties[1],gold]);
      const margin=ranked[1]?Math.ceil(1.96*Math.hypot(peak.error,ranked[1].error)):0;
      const expected=[peak.i,preferred.i,dps.i,gold?.i??-1,Number(ties.length===1),margin,ties.length,...ties.map(r=>r.i),
        ...order.filter(r=>!full||visible.has(r)).map(r=>r.i)];
      assert.deepEqual(Array.from(gearNumbers(76,data,[1000,Number(value),1,Number(full),...refined.map(r=>r.i)],7+rows.length*2)),expected);
      controls++;
    }
  }
  assert.equal(controls,400);
});
