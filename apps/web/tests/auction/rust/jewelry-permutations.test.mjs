import test from "node:test";
import assert from "node:assert/strict";
import { gearNumbers } from "../../../lib/wow/auctionGearCore.ts";

test("Receipt exchange matches both SKU and effect, keeps the physical host, and preserves single and joint order",()=>{
  // Each pair shares purchases 1 and 2, except the last socket on the neck.
  // Empty, retained and unrecognized installations have no supplied entry.
  const axes=[[0,1,2,4],[0,2,1,3],[0,2,1,5],[0,1,2,6],[0,1,2,7],[0,1,2,7]];
  const sockets=[-1,0,-1,0,0,1];
  const rows=axes.flatMap((list,axis)=>list.flatMap((effect,index)=>index?[axis,index,effect,
    90+effect+(axis===4&&effect===2?100:0)]:[]));
  const table=gearNumbers(86,Float64Array.from(rows),axes.flatMap((a,i)=>[sockets[i],a.length]),400);
  assert.equal(table[0],2);
  assert.equal(table[1],0);
  for(let n=0;n<256;n++){
    const source=[0,1,2,3].map(i=>Math.trunc(n/4**i)%4).concat([2,1]);
    const exchange=(indices,a,b)=>{
      const x=indices[a],y=indices[b];
      if(![1,2].includes(x)||![1,2].includes(y)||x!==y)return;
      const result=indices.slice();
      result[a]=result[b]=3-x;
      return result;
    };
    const first=exchange(source,0,2),second=exchange(source,1,3);
    for(const joint of [0,1]){
      const expected=[first,second,joint&&first&&exchange(first,1,3)].filter(Boolean);
      assert.deepEqual([...gearNumbers(87,table,[joint,...source],24)],expected.flat());
    }
  }
});
