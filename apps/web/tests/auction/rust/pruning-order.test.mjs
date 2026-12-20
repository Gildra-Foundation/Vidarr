import test from "node:test";
import assert from "node:assert/strict";
import { gearNumbers } from "../../../lib/wow/auctionGearCore.ts";

test("A fixed replacement proof outranks only invalid choices at the same or earlier digit",()=>{
  // Each higher digit can rule out one specific physical lower choice.
  // Indices use a low-first cursor. Change prices and lower choices
  // independently so that both orders of the two decisions are exercised.
  let checks=0;
  for(let trial=0;trial<27;trial++){
    const table=[],axes=[];
    for(let i=0;i<4;i++){
      const rows=[];
      for(let j=0;j<3;j++){
        const price=1+((trial+i*7+j*3)%17), tier=table.length;
        table.push(price);
        const offset=table.length;
        rows.push(offset);
        table.push(1+3*i+j,1,1+3*i+j,0,0,0,-1,-1,0,0,tier,0);
      }
      axes.push(rows);
    }
    const rules=new Map();
    for(let high=1;high<4;high++){
      const low=(trial+high*5)%high;
      const trigger=axes[high][(trial+high)%3];
      const witness=axes[low][(trial+low*2)%3];
      const kind=trial%3;
      table[trigger+11]=table.length;
      table.push(1,low,kind,1,witness);
      rules.set(trigger,{low,witness,kind});
    }
    const data=Float64Array.from(table);
    for(let pos=0;pos<81;pos++){
      const seats=axes.map((axis,i)=>axis[Math.trunc(pos/3**i)%3]);
      const args=[0,5+trial,1,...seats];
      let expected=Array.from(gearNumbers(32,data,args,15));
      for(let i=3;i>=(expected[0]<0?expected[1]:0);i--){
        const rule=rules.get(seats[i]);
        if(rule&&seats[rule.low]===rule.witness){
          expected=[-6,rule.low,rule.kind,i];break;
        }
      }
      assert.deepEqual([...gearNumbers(85,data,args,15)],expected);
      checks++;
    }
  }
  assert.equal(checks,2187);
});
