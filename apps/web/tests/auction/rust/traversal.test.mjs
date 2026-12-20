import assert from "node:assert/strict";
import { test } from "node:test";
import { gearTraversal, rankGear } from "../../../lib/wow/auctionGearCore.ts";

const enabled = Boolean(process.env.GILDRA_GEAR_WASM);
test("Stable order retains pairs tied on both quantities", () => {
  const values = [1,2,3,4,5].map(i => ({ i, score:i % 3, priority:Number(i === 3) }));
  assert.deepEqual(rankGear(values, x=>x.score, x=>x.priority).map(x=>x.i), [3,2,5,1,4]);
});
test("Rust traversal matches every resumed cursor and first invalid prefix", { skip: !enabled }, () => {
  let seq = 2197;
  const rand = n => ((seq = (Math.imul(seq,1664525) + 1013904223) >>> 0) % n);
  for (let trial = 0; trial < 120; trial++) {
    const budget = trial === 0 ? Number.MAX_SAFE_INTEGER : rand(100);
    const groups = Array.from({length: 1+rand(5)}, () => Array.from({length: 1+rand(4)}, () => {
      const itemId = rand(12)+1;
      return { options:[{auctionId:itemId, candidate:{itemId}, costCopper:trial===0 ? budget : rand(25)+1}] };
    }));
    const it = gearTraversal(groups, budget, group=>group.options[0]);
    assert.ok(it);
    const cursor = groups.map(()=>0);
    for (;;) {
      const seen = new Set();
      let left = budget, decision = -1;
      for (let j=0;j<cursor.length;j++) if(cursor[j]) {
        const o = groups[j][cursor[j]-1].options[0];
        if (seen.has(o.auctionId)) { decision=-2; break; }
        seen.add(o.auctionId);
        if (left<o.costCopper) {decision=j;break;}
        left -= o.costCopper;
      }
      assert.equal(it.decision(cursor),decision);
      const axis=rand(10)===0 ? rand(cursor.length) : decision>=0 ? decision : cursor.length-1;
      const next = [...cursor];
      const advanced=it.advance(next,axis);
      cursor.fill(0,axis+1);
      let i=axis;
      while(i>=0 && ++cursor[i]>groups[i].length)cursor[i--]=0;
      if(i<0){assert.equal(advanced,false);break;}
      if(advanced)assert.deepEqual(next,cursor);
    }
  }
});

test("Decimals round-trip exact mixed-radix progress beyond 128 bits", async()=>{
  const {gearDomain} = await import("../../../lib/wow/auctionGearCore.ts");
  const widths=Array.from({length:16},(_,i)=>1001+i);
  const domain=gearDomain(widths);
  const count=widths.reduce((x,w)=>x*BigInt(w),1n);
  assert.equal(domain.count,count.toString());
  assert.throws(()=>domain.position(domain.count),/invalid_search_checkpoint/);
  const cursor=domain.position(String(count-2n));
  assert.equal(domain.ordinal(cursor),String(count-2n));
  assert.equal(domain.remaining(cursor,2),2n);
  assert.equal(domain.advance(cursor,2),false);
  assert.equal(domain.ordinal(cursor),"0");
  const old = [1,1,1];
  assert.equal(gearDomain([2,2,2]).advance(old,0,true),false);
  assert.deepEqual(old,[0,1,1]);
});

test("Conflicting aliases require joint validation even with intervening groups",()=>{
  const group=(itemId,costCopper,id)=>({options:[{auctionId:7,candidate:{itemId},costCopper,id}]});
  const search=gearTraversal([[group(2,7,"a"),group(2,7,"b")],[group(3,5,"c"),group(3,5,"d")]],12);
  for(const cursor of [[1,1],[1,2],[2,1],[2,2]]) assert.equal(search.decision(cursor),-2);
  const plain=gearTraversal([[group(1,11,"a")]],11);
  assert.equal(plain.decision([1]),-1);
  assert.equal(plain.cost([1]),11);
});

test("Pruned suffix excludes the current axis at every intermediate offset",async()=>{
  const {gearDomain} = await import("../../../lib/wow/auctionGearCore.ts");
  const domain=gearDomain([3,4,5]);
  for(let at=0;at<60;at++) {
    const cursor=domain.position(String(at));
    for (const [axis,width] of [20,5,1].entries())
      assert.equal(domain.remaining(cursor,axis),BigInt(width-at%width));
  }
});

test("Mixed-radix enhancement pruning lands exactly at the next suffix past 2^128",async()=>{
  const {gearDomain} = await import("../../../lib/wow/auctionGearCore.ts");
  const widths=Array(38).fill(17);
  const d=gearDomain(widths);
  for (const cursor of [0n,1n,16n,17n,2n**130n,BigInt(d.count)-1n])
    for(let i=0;i<widths.length;i++){
      const size=17n**BigInt(i);
      assert.equal(d.skipLowDigits(cursor,i),(cursor/size+1n)*size);
    }
});

test("Warm starts and proofs run before pricing, even after jumping into the middle of a suffix",()=>{
  const group=(id,price)=>({options:[{id:String(id),candidate:{itemId:id},auctionId:id,costCopper:price}]});
  const groups=[[group(1,11),group(2,2)],[group(3,3),group(4,4)],[group(5,1),group(6,7)]];
  const mirrors={left:0,axis:1,leftRank:[0,1,2],rightRank:[0,1,2]};
  const seeds=[[0,3],[1,3,5],[],[3,4]];
  const rejected=new Set([groups[2][1]]);
  const it=gearTraversal(groups,8);
  it.configure(rejected,seeds,mirrors);
  for(let i=0;i<27;i++){
    const [a,b,c]=[Math.trunc(i/9),Math.trunc(i/3)%3,i%3];
    const cursor=[a,b,c];
    const ids=cursor.flatMap((v,k)=>v?[2*k+v-1]:[]);
    let decision=-1, spent=0;
    if(c===2)decision=-6;
    else if(a>b&&b>0)decision=-5;
    else if(seeds.some(row=>row.join(",")===ids.join(",")))decision=-3;
    else for(const [k,v] of cursor.entries()){
      if(v)spent+=groups[k][v-1].options[0].costCopper;
      if(spent>8){decision=k;break;}
    }
    assert.equal(it.decision(cursor),decision,JSON.stringify(cursor));
    if(decision===-1)assert.equal(it.cost(cursor),spent);
    const step=decision<=-4?-4-decision:decision>=0?decision:2;
    const higher=3**(2-step), expected=i+higher-i%higher;
    if(it.advance(cursor,step))assert.equal(cursor[0]*9+cursor[1]*3+cursor[2],expected);
  }
});
