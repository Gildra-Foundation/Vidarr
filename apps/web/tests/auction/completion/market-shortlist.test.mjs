import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {marketDpsShortlist} from '../../../lib/wow/auctionGearMarketFinal.ts';

test('retain five distinct measured receipts across the same seed and skip invalid prices',()=>{
  const {offer,best}=marketDpsShortlist();
  function add(key,dps,totalCopper,itemsCopper=1,status='priced'){
    const configuration={key,totalCopper,itemsCopper,status};
    const simulation={dps};
    offer(configuration,()=>({configuration,simulation,optionIds:['ring']}),simulation);
    assert.ok(best.length<=5);
  }
  for(const key of 'hgfedcba') add(key,120,50);
  add('a',120,40);
  add('b',120,90);
  add('z',130,100);
  add('invalid',999,null);
  add('baseline',999,0,0);
  add('over',999,100,1,'over_budget');
  assert.deepEqual(best.map(r=>[r.configuration.key,r.configuration.totalCopper]),
    [['z',100],['a',40],['b',50],['c',50],['d',50]]);
});

for(const spec of ['frost','fury']) test('retain the archived purchase leaders for '+spec,()=>{
  const {screen}=JSON.parse(readFileSync(new URL('../../../../../standalone/retail-formulas/tests/ring_'+spec+'_joint.json',import.meta.url)));
  const {offer,best}=marketDpsShortlist();
  for(const [index,{sample:simulation,receipt:{result}}] of screen.entries()){
    const configuration={...result,status:'priced',key:String(index)};
    offer(configuration,()=>({configuration,simulation,index}),simulation);
  }
  const expected=screen.map((r,i)=>i).slice(1).sort((a,b)=>screen[b].sample.dps-screen[a].sample.dps);
  assert.deepEqual(best.map(r=>r.index),expected.slice(0,5));
});
