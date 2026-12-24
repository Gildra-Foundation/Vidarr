// Feed a separately enumerated SimC fixture to the interactive auction path.
// The selection algorithm sees only 100-iteration measurements on demand.
import assert from 'node:assert/strict';
import {parseAuctionSnapshotRows} from '../lib/wow/auctionMarket.ts';
import {auctionVariantKey} from '../lib/wow/auctionItemVariant.ts';
import {equipmentCompatibility} from '../lib/wow/gearCompatibility.ts';
import {auctionGearMechanicalKey} from '../lib/wow/auctionGearMechanicalCache.ts';
import {prepareGearLoadout} from '../lib/wow/gearSimulation.ts';
import {parseAuctionListings} from '../lib/wow/auctionBrowser.ts';
import {summarizeAuctions} from '../lib/wow/auctionMarketSummary.ts';
import {screenMarket,verifyMarketCandidates} from '../lib/wow/auctionGearMarketFinal.ts';
import {replayReceipt} from './replay-auction-receipt.mjs';

const mixedSlots=['FEET','WAIST','TRINKET_1','TRINKET_2','MAIN_HAND','OFF_HAND'];
const key=(purchases,gem)=>JSON.stringify([Object.entries(purchases).sort(),gem]);
const fields=item=>({inventoryType:item.inventory_type,itemSubclassId:item.item_subclass,itemId:item.id});

export function mixedInput(market,data,cache,instances) {
  const selectedSlots=data.selectedSlots??mixedSlots;
  const {offers,intake}=parseAuctionSnapshotRows(market);
  const {catalog,spec:specId,rows}=data;
  const engine='SimulationCraft fixture · '+data.revision;
  const options=[];
  for(const offer of offers){
    if(offer.buyoutCopper>market.budgetCopper) continue;
    const item=catalog[offer.itemId];
    assert.equal(item.id,offer.itemId);
    assert.equal(item.unknown_bonus_count,0);
    assert.equal(item.encoded_item,item.name+',id='+item.id+',bonus_id='+offer.bonusIds.join('/'));
    const socketColors=item.socket_colors.map(x=>{assert.ok(x===0||x===7);return x===7?14:0;});
    const enhancements={status:'verified',socketCount:socketColors.filter(Boolean).length,socketColors,
      socketBonusId:0,requiredProfessionId:item.required_profession_id,requiredProfessionRank:0};
    const variantKey=auctionVariantKey(offer);
    const variant={key:variantKey,itemLevel:item.ilevel,bonusIds:offer.bonusIds,contextId:offer.contextId,
      modifiers:offer.modifiers,resolution:{engine,metadataVersion:3,enhancements}};
    for(const slotType of selectedSlots){
      const identity={slotType,itemClassId:item.item_class,...fields(item)};
      if(equipmentCompatibility({...identity,specId,classId:data.classId??(specId===251?6:1)})) continue;
      const candidate={...identity,name:item.name,eligible:true,compatibility:{specId},
        constraints:{setId:item.set_id||undefined,requiredLevel:item.required_level,uniqueEquipped:item.unique_equipped},variants:[variant]};
      options.push({candidate,variantKey,id:offer.auctionId+':'+slotType,auctionId:offer.auctionId,
        quantity:offer.quantity,costCopper:offer.buyoutCopper});
    }
  }
  const loadout=Object.entries(data.loadout).map(([slotType,item])=>({slotType,...fields(item),uniqueEquipped:item.unique_equipped}));
  const currentBySlot=new Map(Object.entries(data.loadout).map(([slot,item])=>[slot,{itemLevel:item.ilevel,itemId:item.id}]));
  const marketTime=new Date().toISOString();
  const prices=Object.fromEntries(summarizeAuctions(parseAuctionListings(market.regional,'commodities')));
  const quote=async()=>({prices,fetchedAt:new Date().toISOString(),sourceUpdatedAt:marketTime});
  const lookup=instances?null:new Map(rows.map((row,i)=>[key(row.purchases,row.gem),i]));
  if(lookup) assert.equal(lookup.size,rows.length);
  const seen=new Set([0]);
  const reuse={hits:0,misses:0};
  const measurement=score=>({engine,iterations:score.n,confidence:95,dps:score.dps,dpsError:score.se});
  function locate(picks,owned){
    if(instances) return instances.locate(picks,owned,loadout);
    assert.ok(!owned?.length);
    const changes=Object.fromEntries(picks.map(o=>[o.candidate.slotType,o.auctionId]));
    const gems=picks.flatMap(o=>o.customization?.gemIds??[]).filter(Boolean);
    assert.ok(gems.length<=1 && picks.every(o=>!o.customization?.enchantId));
    const i=lookup.get(key(changes,gems[0]??0));
    assert.notEqual(i,undefined,JSON.stringify({changes,gems}));
    const plan=prepareGearLoadout({selections:picks,equipment:{equipped_items:[]},loadout,specId});
    assert.deepEqual(plan.removedSlots,rows[i].gear.off_hand==='none'?['OFF_HAND']:[]);
    return i;
  }
  const context={coverage:{discoveryComplete:true},market:{id:'fixture',sourceUpdatedAt:marketTime},
    profileFingerprint:data.sha256,specId,specSlug:data.specSlug??({72:'fury',71:'arms',251:'frost'})[specId],
    loadout,currentBySlot,armory:{equipment:instances?.equipment??{equipped_items:[]}},character:{level:90,region:'eu'},
    input:{scenario:'single-target',selectedSlots,budgetCopper:market.budgetCopper},
    encounter:{fightLengthSeconds:120,targets:1},simulate:async(picks,signal,owned)=>{
      signal.throwIfAborted();
      const i=locate(picks,owned);
      assert.ok(!seen.has(i),'repeated measurement of row '+i);
      seen.add(i);
      if(!cache) return measurement(rows[i].screen);
      const {changes,removedSlots}=prepareGearLoadout({selections:picks,equipment:context.armory.equipment,loadout,specId});
      const scoreKey=auctionGearMechanicalKey(context.profileFingerprint,{
        spec:context.specSlug,scenario:context.input.scenario,...context.encounter,removedSlots,ownedChanges:owned,
      },{changes,options:picks,engine,playerLevel:90});
      const hit=cache.get(scoreKey,engine);
      if(hit){
        reuse.hits++;
        assert.deepEqual(hit,measurement(rows[i].screen));
        return hit;
      }
      reuse.misses++;
      const score=measurement(rows[i].screen);
      cache.set(scoreKey,score);
      return score;
    }};
  context.simulate.concurrency=async()=>2;
  const index=row=>{
    const gem=row.configuration.slots.flatMap(slot=>slot.gemIds).find(Boolean)??0;
    const i=instances?instances.index(row,options,loadout):lookup.get(key(Object.fromEntries(row.purchases.map(p=>[p.slotType,p.auctionId])),gem));
    const {itemsCopper,totalCopper}=row.configuration;
    assert.equal(totalCopper,rows[i].cost);
    const receipt={budgetCopper:market.budgetCopper,result:{purchases:row.purchases,itemsCopper,totalCopper,enhancement:row}};
    assert.ok(replayReceipt(receipt,market,market.regional).exact);
    return i;
  };
  return {context,options,baseline:measurement(rows[0].screen),seen,quote,index,locate,measurement,intake,reuse};
}

export async function screenMixed(input,limit=Infinity,previous){
  const {context,options,baseline,seen,quote,index}=input;
  const signal=new AbortController().signal;
  let page=previous,result;
  const pages=[];
  do {
    const target=seen.size+limit;
    result=await screenMarket(context,options,baseline,[],signal,quote,{previous:page,
      save:p=>{page=structuredClone(p);},shouldYield:()=>seen.size>=target});
    const progress=result.candidates.stage.marketProgress;
    pages.push({...progress,seen:seen.size});
    if(progress.processed===progress.positions&&!progress.pendingEnhancements) break;
    assert.ok(pages.length<100);
  }while(true);
  return {...result,page,pages,finalists:result.candidates.stage.recommendations.map(index)};
}

export async function confirmMixed(input,screened,evaluate){
  const {context,options,locate,measurement,quote,index}=input;
  const signal=new AbortController().signal;
  const runs=[];
  context.simulate=async(picks,signal,owned,mode)=>{
    assert.ok(['finalist','confirm'].includes(mode));
    const i=locate(picks,owned);
    const n=mode==='confirm'?2000:750;
    const score=await evaluate(i,n,signal);
    assert.equal(score.n,n);
    runs.push({i,...score});
    return measurement(score);
  };
  context.simulate.concurrency=async()=>2;
  const stage=await verifyMarketCandidates(context,options,screened,signal,quote);
  const purchases=stage.recommendations.map(index);
  const alternatives=(stage.comparablePurchases??[]).map(index);
  runs.sort((a,b)=>a.n-b.n||a.i-b.i);
  const reasons=stage.reasons.filter(r=>r.endsWith('_unresolved'))??[];
  return {runs,purchases,reasons,alternatives,stage};
}
