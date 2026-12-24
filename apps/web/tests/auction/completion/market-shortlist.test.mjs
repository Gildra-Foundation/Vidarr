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
  const measure=index=>({engine,iterations:100,confidence:95,dps:screen[index].sample.dps,dpsError:screen[index].sample.se});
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

import {screenMarket} from '../../../lib/wow/auctionGearMarketFinal.ts';
import {marketSeeds,newMarketCursor} from '../../../lib/wow/auctionGearMarketSeeds.ts';
import {parseAuctionSnapshotRows} from '../../../lib/wow/auctionMarket.ts';
import {auctionVariantKey} from '../../../lib/wow/auctionItemVariant.ts';

const fixture=name=>JSON.parse(readFileSync(new URL('../../../../../standalone/retail-formulas/tests/ring_'+name+'.json',import.meta.url)));
function marketInput(spec) {
  const market=fixture('lots'), {catalog,screen,regional,spec:specId}=fixture(spec+'_joint');
  const selectedSlots=['FINGER_1','FINGER_2'], engine='SimulationCraft fixture · 18428cd';
  const options=parseAuctionSnapshotRows(market).offers.filter(o=>o.buyoutCopper<=market.budgetCopper).flatMap(o=>{
    const variantKey=auctionVariantKey(o),item=catalog.metadata[variantKey];
    const socketColors=item.socket_colors.map(x=>x===7?14:0);
    const enhancements={status:'verified',socketCount:socketColors.filter(Boolean).length,socketColors,
      socketBonusId:0,requiredProfessionId:0,requiredProfessionRank:0};
    const variant={key:variantKey,itemLevel:item.ilevel,bonusIds:o.bonusIds,contextId:o.contextId,
      modifiers:o.modifiers,resolution:{engine,metadataVersion:3,enhancements}};
    return selectedSlots.map(slotType=>({id:o.auctionId+':'+slotType,auctionId:o.auctionId,
      quantity:o.quantity,costCopper:o.buyoutCopper,variantKey,candidate:{
        slotType,itemId:item.id,name:item.name,eligible:true,itemClassId:item.item_class,
        itemSubclassId:item.item_subclass,inventoryType:item.inventory_type,compatibility:{specId},
        constraints:{requiredLevel:item.required_level,uniqueEquipped:item.unique_equipped},variants:[variant]}}));
  });
  const lookup=new Map(screen.map(({receipt:{result}},i)=>[key(result.purchases,result.enhancement?.configuration.slots),i]));
  const measure=i=>({engine,iterations:100,confidence:95,dps:screen[i].sample.dps,dpsError:screen[i].sample.se});
  const seen=new Set([0]);
  const context={coverage:{discoveryComplete:true},market:{id:'fixture',sourceUpdatedAt:new Date().toISOString()},profileFingerprint:spec,
    specId,specSlug:spec,loadout:catalog.loadout,currentBySlot:new Map(),armory:{equipment:{equipped_items:[]}},
    character:{level:90,region:'eu'},input:{scenario:'single-target',selectedSlots,budgetCopper:market.budgetCopper},
    encounter:{fightLengthSeconds:120,targets:1},simulate:async selected=>{
      const index=lookup.get(key(selected.map(o=>({slotType:o.candidate.slotType,auctionId:o.auctionId})),
        selected.map(o=>({slotType:o.candidate.slotType,...o.customization}))));
      assert.notEqual(index,undefined);
      seen.add(index);
      return measure(index);
    }};
  const prices=Object.fromEntries(summarizeAuctions(parseAuctionListings(regional,'commodities')));
  return {context,options,baseline:measure(0),seen,prices,screen,lookup};
}

for(const spec of ['frost','fury']) test('screen raw ring offers with no supplied leaders for '+spec,async()=>{
  const {context,options,baseline,seen,prices,screen,lookup}=marketInput(spec);
  let quotes=0;
  const start=performance.now();
  const {candidates,reasons}=await screenMarket(context,options,baseline,[],new AbortController().signal,async()=>{
    quotes++;
    return {prices,fetchedAt:new Date().toISOString(),sourceUpdatedAt:new Date().toISOString()};
  });
  const finalists=candidates.stage.recommendations.slice(0,5).map(r=>{
    const i=lookup.get(key(r.purchases,r.configuration.slots));
    assert.equal(r.configuration.totalCopper,screen[i].receipt.result.totalCopper);
    return i;
  });
  console.log({spec,quotes,count:seen.size,finalists,ms:performance.now()-start,reasons:[...reasons]});
  assert.equal(seen.size,screen.length);
  assert.ok(quotes>0&&quotes<=2);
  assert.deepEqual(finalists,screen.map((_,i)=>i).slice(1).sort((a,b)=>screen[b].sample.dps-screen[a].sample.dps).slice(0,5));
});

test('supplemental traversal observes cancellation and time bounds',async()=>{
  const {context,options}=marketInput('frost');
  const controller=new AbortController();
  const seeds=(pool,yieldNow=false)=>marketSeeds(context,pool,controller.signal,()=>yieldNow,newMarketCursor()).next();
  assert.deepEqual(await seeds(options,true),{done:true,value:'yielded'});
  controller.abort();
  await assert.rejects(seeds(options),{name:'AbortError'});
});

import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {refineEnhancementLeaders,refreshEnhancementLeaders} from '../../../lib/wow/auctionEnhancementLeaders.ts';

const live=process.env.GILDRA_MARKET_SIMC;
const execute=promisify(execFile);
const worker=`
from pathlib import Path
import json,sys,resource
from hashlib import sha256
from retail_search.simc_live import measure
binary,profiles,name,i,n,seed=sys.argv[1:]
data=json.loads((Path("retail-formulas/tests")/f"ring_{name}_joint.json").read_bytes())
profile=Path(profiles)/data["profile"]
if sha256(profile.read_bytes()).hexdigest()!=data["sha256"]: raise ValueError("profile")
score=measure(Path(binary),profile,data["spec"],data["screen"][int(i)]["gear"],int(n),int(seed))
print(json.dumps(dict(**score,rss=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)))
`;
if(live) for(const spec of ['frost','fury']) test('live market '+spec,async()=>{
  const {context,options,prices,lookup,screen}=marketInput(spec);
  const signal=new AbortController().signal;
  const sourceUpdatedAt=new Date().toISOString();
  const quote=async()=>({prices,fetchedAt:new Date().toISOString(),sourceUpdatedAt});
  const paged=process.env.GILDRA_MARKET_PAGED==='1';
  const runs={100:[],750:[],2000:[]};
  const started=performance.now();
  context.simulate=async(selected,signal,owned,mode)=>{
    assert.ok(!owned?.length);
    const i=lookup.get(key(selected.map(o=>({slotType:o.candidate.slotType,auctionId:o.auctionId})),
      selected.map(o=>({slotType:o.candidate.slotType,...o.customization}))));
    assert.notEqual(i,undefined);
    const n=mode==='confirm'?2000:mode==='finalist'?750:100;
    const seed=(spec==='frost'?530000000:540000000)+(paged?20000000:0)+n*100+i;
    const {stdout}=await execute('python3',['-c',worker,live,process.env.GILDRA_MARKET_MID2,spec,String(i),String(n),String(seed)],
      {cwd:new URL('../../../../../standalone/',import.meta.url),signal});
    const score=JSON.parse(stdout);
    runs[n].push({i,...score});
    return {engine:'SimulationCraft fixture · 18428cd',iterations:n,confidence:95,dps:score.dps,dpsError:score.se};
  };
  context.simulate.concurrency=async()=>2;
  const baseline=await context.simulate([],signal);
  const pages=[];
  let page,screened;
  do {
    const limit=runs[100].length+13;
    screened=await screenMarket(context,options,baseline,[],signal,quote,paged?{
      previous:page,save:p=>{page=JSON.parse(JSON.stringify(p));},shouldYield:()=>runs[100].length>=limit,
    }:undefined);
    const progress=screened.candidates.stage.marketProgress;
    pages.push({...progress,simulations:runs[100].length});
    assert.ok(pages.length<10);
    if(!paged||progress.processed===progress.positions) break;
  }while(true);
  const {candidates,reasons}=screened;
  const screenMs=performance.now()-started;
  const precise=await refineEnhancementLeaders(candidates,context,options,signal,true);
  const final=precise?.stage.recommendations.length?await refreshEnhancementLeaders(precise,context,options,signal,quote):undefined;
  const purchases=final?.stage.recommendations.map(r=>lookup.get(key(r.purchases,r.configuration.slots)))??[];
  const result={spec,pages,screenMs,totalMs:performance.now()-started,domain:screen.length,
    reasons:[...new Set([...reasons,...(precise?.stage.reasons??[])])],purchases,runs};
  console.log('MEASURED '+JSON.stringify(result));
  if(paged){
    assert.ok(pages.length>1);
    assert.equal(runs[100].length,screen.length);
    assert.equal(new Set(runs[100].map(s=>s.i)).size,screen.length);
    const top=runs[100].filter(s=>s.i).sort((a,b)=>b.dps-a.dps).slice(0,5);
    assert.ok(top.every(x=>runs[750].some(s=>s.i===x.i)));
  }
  assert.ok(runs[750].length>=6);
  assert.ok(purchases.every(i=>i>0&&runs[750].some(s=>s.i===i)));
});

test('two available workers cover the same receipts without simulating the unchanged baseline',async()=>{
  const {context,options,baseline,prices,seen,screen}=marketInput('frost');
  const simulate=context.simulate;
  let active=0,peak=0,calls=0;
  context.simulate=async(selected,...args)=>{
    assert.ok(selected.length);
    peak=Math.max(peak,++active);
    calls++;
    await new Promise(resolve=>setImmediate(resolve));
    active--;
    return simulate(selected,...args);
  };
  context.simulate.concurrency=async()=>2;
  const requested=new Set();
  const quote=async(_,ids)=>{
    ids.forEach(id=>requested.add(id));
    return {prices,fetchedAt:new Date().toISOString(),sourceUpdatedAt:new Date().toISOString()};
  };
  const {candidates}=await screenMarket(context,options,baseline,[],new AbortController().signal,quote);
  assert.ok(requested.size>0);
  assert.deepEqual(candidates.stage.commodityCoverage,{
    requested:requested.size,missing:[...requested].filter(id=>!prices[id]?.ladder.length).length
  });
  assert.equal(peak,2);
  assert.equal(active,0);
  assert.equal(calls,screen.length-1);
  assert.equal(seen.size,screen.length);
  assert.ok(candidates.stage.recommendations.every(r=>r.optionIds.length));
});

test('a failed supplementary lane cancels its sibling before returning',async()=>{
  const {context,options,baseline,prices}=marketInput('fury');
  let calls=0,cancelled=false;
  context.simulate=async(_,signal)=>{
    if(++calls===2) throw new Error('test_worker_error');
    return new Promise((_,reject)=>signal.addEventListener('abort',()=>{
      cancelled=true;
      reject(signal.reason);
    },{once:true}));
  };
  context.simulate.concurrency=async()=>2;
  const quote=async()=>({prices,fetchedAt:new Date().toISOString(),sourceUpdatedAt:new Date().toISOString()});
  await assert.rejects(screenMarket(context,options,baseline,[],AbortSignal.timeout(3000),quote),/test_worker_error/);
  assert.equal(calls,2);
  assert.ok(cancelled);
});

test('resume a partially enhanced receipt without replaying measured purchases',async()=>{
  for(const spec of ['frost','fury']){
    const {context,options,baseline,prices,screen,seen,lookup}=marketInput(spec);
    const simulate=context.simulate;
    let calls=0,page;
    context.simulate=async(...args)=>{calls++;return simulate(...args);};
    const timestamp=new Date().toISOString();
    const quote=async()=>({prices,sourceUpdatedAt:timestamp,fetchedAt:timestamp});
    const save=value=>{page=JSON.parse(JSON.stringify(value??null));};
    const run=limit=>screenMarket(context,options,baseline,[],new AbortController().signal,quote,
      {previous:page,save,shouldYield:()=>calls>=limit});
    const first=await run(2);
    assert.ok(first.reasons.has('market_preview_timeout'));
    assert.equal(page.cursor.pending.length,1);
    assert.equal(Object.keys(page.partial).length,1);
    const partial=await run(10);
    assert.ok(partial.reasons.has('market_preview_timeout'));
    assert.equal(calls,10);
    const {candidates,reasons}=await run(Infinity);
    assert.ok(!reasons.has('market_preview_timeout'));
    assert.equal(seen.size,screen.length);
    assert.equal(calls,screen.length-1);
    const progress=candidates.stage.marketProgress;
    assert.equal(progress.processed,progress.positions);
    assert.equal(progress.pending,0);
    const order=candidates.stage.recommendations.slice(0,5).map(r=>lookup.get(key(r.purchases,r.configuration.slots)));
    assert.deepEqual(order,screen.map((_,i)=>i).slice(1).sort((a,b)=>screen[b].sample.dps-screen[a].sample.dps).slice(0,5));
  }
});

test('restart a saved market page when stock, pricing, profile or encounter changes',async()=>{
  const {context,options,baseline,prices}=marketInput('frost');
  const timestamp=new Date().toISOString();
  const quote=async()=>({prices,sourceUpdatedAt:timestamp,fetchedAt:timestamp});
  let previous;
  await screenMarket(context,options,baseline,[],new AbortController().signal,quote,{save:value=>{previous=value;}});
  assert.equal(previous.cursor.next,previous.cursor.count);
  for(const change of [
    (ctx,offers)=>{offers[0].costCopper++;},
    (ctx,offers)=>{offers.pop();},
    (ctx,offers)=>{offers[1].quantity++;},
    ctx=>{ctx.encounter.targets++;},
    ctx=>{ctx.input.budgetCopper++;},
    ctx=>{ctx.profileFingerprint='other';},
    ctx=>{ctx.market.id='new';},
    ()=>{prices[240900].ladder[0][1]++;},
  ]){
    const copy={...context,encounter:{...context.encounter},input:{...context.input},market:{...context.market}};
    const offers=structuredClone(options);
    change(copy,offers);
    const saves=[];
    await screenMarket(copy,offers,baseline,[],new AbortController().signal,quote,
      {previous,save:value=>saves.push(value),shouldYield:()=>true});
    assert.equal(saves[0],undefined);
    assert.equal(saves.at(-1).cursor.next,'1');
    assert.equal(saves.at(-1).best.length,0);
  }
});
