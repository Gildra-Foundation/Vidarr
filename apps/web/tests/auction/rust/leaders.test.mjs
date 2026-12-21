import {test} from "node:test";
import assert from "node:assert/strict";
import {gearReceiptLeaders} from "../../../lib/wow/auctionGearCore.ts";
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

test("Streaming receipts preserve both winners, both interval endpoints, paid aliases and the top three",()=>{
  let n=0;
  for (const value of [false,true]) for (const cap of [1,2,3]) for (const exact of [false,true]) {
    const base=1000,error=2;
    const cost=row=>row.configuration.totalCopper, score=row=>row.simulation.dps, key=row=>row.configuration.key;
    const dps=(a,b)=>score(b)-score(a)||cost(a)-cost(b)||key(a).localeCompare(key(b));
    const rate=row=>cost(row)?(score(row)-base)/cost(row):Math.sign(score(row)-base)*Infinity||0;
    const per=(a,b)=>rate(b)-rate(a)||dps(a,b);
    const order=value?per:dps;
    const endpoint=(row,prev,ref)=>score(row)>ref && (!prev ||
      (cost(row)/(score(row)-ref)-cost(prev)/(score(prev)-ref)||dps(row,prev))<0) ? row : prev;
    let active=[],top=[],efficient,peak,confirmed,low,high;
    for(let i=0;i<220;i++) {
      const row={simulation:{dps:base+((i*37)%29-8),dpsError:i%4},
        configuration:{key:String((i*37)%29).padStart(3,"0"),totalCopper:[0,1,1,2,3,7,2**45,9][i%8]}};
      const prev=[top[0],top[1],top[2],efficient,peak,confirmed,low,high];
      const result=gearReceiptLeaders(row,prev,active,base,error,value,exact,true,cap);
      const add=(rows,cmp,limit)=>{
        const j=rows.findIndex(x=>key(x)===key(row));
        if(j<0)rows.push(row);
        else if(cost(row)<cost(rows[j]))rows[j]=row;
        return rows.sort(cmp).slice(0,limit);
      };
      active=add(active,order,cap);
      if(exact)top=add(top,dps,3);
      if(score(row)-base>1.96*Math.hypot(error,row.simulation.dpsError)) {
        if(!peak||dps(row,peak)<0)peak=row;
        if(!efficient||per(row,efficient)<0)efficient=row;
        confirmed=value?efficient:peak;
        low=endpoint(row,low,base-1.96*error);
        high=endpoint(row,high,base+1.96*error);
      }
      if(confirmed&&!active.some(x=>key(x)===key(confirmed))) {
        if(active.length===cap)active.pop();
        active.push(confirmed);active.sort(order);
      }
      assert.deepEqual(result.leaders,[top[0],top[1],top[2],efficient,peak,confirmed,low,high]);
      assert.deepEqual(result.finalists,active);
      n++;
    }
  }
  assert.equal(n,2640);
});

test("A new precision peak invalidates only the affected prefix and retains a distinct runner-up", async()=>{
  const {gearNumbers}=await import("../../../lib/wow/auctionGearCore.ts");
  // Candidate, prior peak, second, confirmed, preferred, tied, outside.
  const table=new Float64Array([
    115,1,7,1,-1, 110,1,3,1,0, 109,2,4,1,0, 110,1,3,1,0,
    110,1,3,1,0, 109,2,4,1,0, 102,1,2,1,0,
  ]);
  const run=(peak,same)=>Array.from(gearNumbers(68,table,[100,peak,same],7));
  assert.deepEqual(run(1,0),[0,1,0,0,-1,-1,1]);
  assert.deepEqual(run(1,1),[0,2,0,0,-1,-1,1]);
  assert.deepEqual(run(0,0),[1,2,0,4,5,0,0]);
  table[0]=110;table[2]=2;
  assert.deepEqual(run(1,1),[0,2,0,0,5,6,0]);
  table[1]=2;
  assert.deepEqual(run(1,1),[0,2,0,0,-1,-1,1]);
  table[0]=109;table[1]=1;
  assert.deepEqual(run(1,0),[1,0,3,0,0,6,0]);
});

test("Auction-wide ranking checks aliases lazily and keeps stable DPS, price and endpoint winners",async()=>{
  const {gearNumbers}=await import("../../../lib/wow/auctionGearCore.ts");
  // dps, price, gain, binary key rank and locale comparison against this receipt.
  const table=new Float64Array([
    115,10,15,2,-1, 120,20,20,0,1, 115,11,15,1,1, 112,5,12,3,-1,
    120,20,20,0,1, 112,5,12,3,-1, 112,5,12,3,-1, 112,5,12,3,-1,
  ]);
  const run=(duplicate,gain=1,retain=1)=>Array.from(gearNumbers(69,table,[retain,duplicate,gain,100,2],7));
  assert.deepEqual(run(-2),[]);
  assert.deepEqual(run(2),[1,0,3,4,5,6,7]);
  assert.deepEqual(run(1),[1,2,3,4,5,6,7]);
  assert.deepEqual(run(-1),[1,0,2,4,5,6,7]);
  table[0]=121;table[1]=1;table[2]=21;
  assert.deepEqual(run(-1,0),[0,1,2,4,5,6,7]);
  assert.deepEqual(run(-1),[0,1,2,0,0,0,0]);
  assert.deepEqual(run(-2,1,0),[0,2,3,0,0,0,0]);
});
