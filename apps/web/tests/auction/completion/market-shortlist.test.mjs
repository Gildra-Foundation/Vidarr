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

import {evaluateAuctionEnhancementStage} from '../../../lib/wow/auctionGearEnhancementStage.ts';
import {parseAuctionListings} from '../../../lib/wow/auctionBrowser.ts';
import {summarizeAuctions} from '../../../lib/wow/auctionMarketSummary.ts';

function key(purchases,slots=[]){
  return JSON.stringify(purchases.map(p=>{
    const slot=slots.find(s=>s.slotType===p.slotType);
    return [p.slotType,p.auctionId,slot?.enchantId||0,...(slot?.gemIds??[]).filter(Boolean)];
  }).sort());
}

for(const spec of ['frost','fury']) test('replay preview on all archived bare seeds for '+spec,async()=>{
  const read=suffix=>JSON.parse(readFileSync(new URL('../../../../../standalone/retail-formulas/tests/ring_'+spec+'_'+suffix+'.json',import.meta.url)));
  const {screen,catalog,regional,spec:specId}=read('joint');
  const prices=Object.fromEntries(summarizeAuctions(parseAuctionListings(regional,'commodities')));
  const engine='SimulationCraft fixture · 18428cd';
  const measure=index=>({engine,iterations:100,confidence:95,dps:screen[index].sample.dps,dpsError:1.96*screen[index].sample.se});
  const lookup=new Map(screen.map(({receipt:{result}},i)=>[key(result.purchases,result.enhancement?.configuration.slots),i]));
  assert.equal(lookup.size,screen.length);
  const shortlist=marketDpsShortlist(),receipts=new Map(),seen=new Set([0]),reasons=new Set();
  for(const {receipt:{budgetCopper,result}} of screen){
    if(result.enhancement||!result.purchases.length) continue;
    const options=result.purchases.map(p=>{
      const {slotType,variantKey,auctionId,quantity,bonusIds,itemLevel}=p;
      const item=catalog.metadata[variantKey];
      const socketColors=item.socket_colors.map(x=>x===7?14:0);
      const enhancements={status:'verified',socketCount:socketColors.filter(Boolean).length,socketColors,
        socketBonusId:0,requiredProfessionId:0,requiredProfessionRank:0};
      return {id:auctionId+':'+slotType,auctionId,quantity,costCopper:p.lotCostCopper,variantKey,
        candidate:{slotType,itemId:item.id,name:item.name,eligible:true,itemClassId:4,itemSubclassId:0,inventoryType:11,
          compatibility:{specId},constraints:{requiredLevel:item.required_level,uniqueEquipped:true},
          variants:[{key:variantKey,itemLevel,bonusIds,modifiers:[],contextId:0,resolution:{engine,metadataVersion:3,enhancements}}]}};
    });
    const stage=await evaluateAuctionEnhancementStage({
      finalists:[{label:'leader',options}],specId,preview:true,includeObjectiveAlternatives:true,
      weightContext:{spec,equipped:new Map()},equipment:{equipped_items:[]},loadout:catalog.loadout,level:90,nativePlayerLevel:90,region:'eu',
      selectedSlots:['FINGER_1','FINGER_2'],engine,profileFingerprint:spec,objective:'dps',budgetCopper,
      encounter:{scenario:'single-target',fightLengthSeconds:120,targets:1},baseline:measure(0),
      state:{checkpoints:{}},signal:new AbortController().signal,shouldYield:()=>false,
      quote:async()=>({prices,sourceUpdatedAt:new Date().toISOString(),fetchedAt:new Date().toISOString()}),
      onMeasured:shortlist.offer,simulateConfiguration:async(_,config)=>{
        const index=lookup.get(key(result.purchases,config.slots));
        assert.ok(index>0);
        assert.equal(config.totalCopper,screen[index].receipt.result.totalCopper);
        receipts.set(config.key,index);seen.add(index);
        return measure(index);
      }});
    for(const reason of stage.reasons) reasons.add(reason);
  }
  const finalists=shortlist.best.map(r=>receipts.get(r.configuration.key));
  const {scores}=read('reference');
  const best=scores.reduce((b,s,i)=>s.dps>scores[b].dps?i:b,0);
  console.log({spec,count:seen.size,finalists,best,reasons:[...reasons]});
  assert.equal(seen.size,screen.length);
  assert.deepEqual(finalists,Array.from(seen).filter(Boolean).sort((a,b)=>screen[b].sample.dps-screen[a].sample.dps).slice(0,5));
  assert.ok(best===0||finalists.includes(best));
});
