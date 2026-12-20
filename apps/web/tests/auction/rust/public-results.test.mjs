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

test("Streaming reports keep both winners through empty and unfinished precision passes",()=>{
  let seed=34127;
  const rand=n=>(seed=(1664525*seed+1013904223)>>>0)%n;
  for(let trial=0;trial<300;trial++){
    const rows=Array.from({length:6},(_,i)=>rand(5)?{i,dps:1001+rand(8),se:rand(4),cost:rand(10),ok:rand(3)>0,key:rand(5)}:undefined);
    const [preferred,outside,confirmed,peak,second,tied]=rows;
    const table=Float64Array.from(rows.flatMap(r=>r?[r.dps,r.se,r.cost,Number(r.ok),r.key]:[0,0,0,0,0]));
    const dps=preferred?.ok?preferred:confirmed??preferred;
    const value=[outside,preferred?.ok?preferred:undefined].filter(Boolean).sort((a,b)=>
      a.cost/(a.dps-1000)-b.cost/(b.dps-1000)||b.dps-a.dps||a.cost-b.cost||a.key-b.key)[0];
    for(const complete of [0,1])for(const byValue of [0,1]){
      const choices=[byValue?value??dps:dps,preferred,value,peak,...(complete?[confirmed,second,tied]:[])];
      const unique=new Map(choices.filter(Boolean).map(r=>[r.key,r]));
      const margin=peak&&second?Math.ceil(1.96*Math.hypot(peak.se,second.se)):0;
      const expected=[dps?.i??-1,value?.i??-1,Number(!tied),margin,...[...unique.values()].flatMap(r=>[r.i,
        Number(!!peak&&Math.abs(peak.dps-r.dps)<=1.96*Math.hypot(peak.se,r.se))])];
      assert.deepEqual([...gearNumbers(78,table,[1000,complete,byValue],16)],expected);
    }
  }
});

test("Only a close screening pair opens a third recheck after both refined scores arrive",()=>{
  const absent=[0,0,0], top=[120,1,100], row=[110,1,100], near=[119,1,100], lower=[95,1,100];
  const picks=(runner,third,precise)=>Array.from(gearNumbers(79,Float64Array.from([top,runner,third,
    absent,lower,[89,1,750],row].flat()),precise,7));
  assert.deepEqual(picks(row,near,[120,1,119,1]),[0,4,6]);
  assert.deepEqual(picks(near,near,[120,1,0,0]),[0,1,4,6]);
  assert.deepEqual(picks(near,near,[120,1,120,1]),[0,1,2,4,6]);
  assert.deepEqual(picks(near,near,[120,1,130,1]),[0,1,4,6]);
  assert.deepEqual(picks(near,row,[99,1,100,1]),[0,1,2,4,6]);
});
