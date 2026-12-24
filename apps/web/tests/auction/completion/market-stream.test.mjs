import test from 'node:test';
import assert from 'node:assert/strict';
import {marketSeeds,newMarketCursor} from '../../../lib/wow/auctionGearMarketSeeds.ts';

function market(count=50,budgetCopper=60000) {
  const selectedSlots=['FINGER_1','FINGER_2'];
  const context={input:{selectedSlots,budgetCopper},specId:72,loadout:[]};
  const options=[];
  for(let i=1;i<=count;i++) for(const slotType of selectedSlots){
    const variantKey='ring-'+i;
    const candidate={slotType,itemId:900000+i,name:variantKey,itemClassId:4,itemSubclassId:0,inventoryType:11,
      constraints:{requiredLevel:90,uniqueEquipped:true},compatibility:{specId:72},eligible:true,
      variants:[{key:variantKey,itemLevel:300+i,bonusIds:[],modifiers:[],contextId:0}]};
    options.push({candidate,variantKey,id:slotType+'-'+i,auctionId:i,costCopper:i*1000,quantity:1});
  }
  return {context,options};
}

const signal=new AbortController().signal;
const key=options=>options.map(o=>o.id).sort().join(',');

test('interrupted 2601-position market matches direct enumeration, including one unfinished lane',async()=>{
  const {context,options}=market();
  const expected=new Set();
  for(let a=0;a<=50;a++) for(let b=0;b<=50;b++){
    if(a===b||a+b>60) continue;
    expected.add([a&&'FINGER_1-'+a,b&&'FINGER_2-'+b].filter(Boolean).join(','));
  }
  const cursor=newMarketCursor();
  const first=marketSeeds(context,options,signal,()=>false,cursor);
  const a=(await first.next()).value,b=(await first.next()).value;
  b.commit();
  const received=new Set([key(b.options)]);
  assert.deepEqual(cursor.pending,[a.position]);
  let checkpoint=JSON.parse(JSON.stringify(cursor)),pages=0;
  while(checkpoint.pending.length||checkpoint.next!==checkpoint.count){
    const start=received.size;
    for await(const row of marketSeeds(context,options,signal,()=>received.size-start>=73,checkpoint)){
      if(received.size===1) assert.equal(row.position,a.position);
      const id=key(row.options);
      assert.ok(!received.has(id),id);
      received.add(id);
      row.commit();
    }
    checkpoint=JSON.parse(JSON.stringify(checkpoint));
    assert.ok(++pages<50);
  }
  assert.equal(checkpoint.count,'2601');
  assert.ok(pages>10);
  assert.deepEqual(received,expected);
});

test('reject impossible cursor positions and duplicate lane claims',async()=>{
  const {context,options}=market(10);
  for(const cursor of [{next:'0',pending:[]},{next:'122',pending:[]},{next:'2',pending:['2']},
    {next:'2',pending:['1','1']},{next:'1',count:'11',pending:[]}]){
    await assert.rejects(marketSeeds(context,options,signal,()=>false,cursor).next(),/invalid_search_checkpoint/);
  }
});

import {screenMarket} from '../../../lib/wow/auctionGearMarketFinal.ts';

test('paged two-worker screens retain a late winning pair and match the full independent ranking',async()=>{
  const {context,options}=market(20,30000);
  const engine='SimulationCraft fixture · 18428cd';
  const measure=dps=>({engine,iterations:100,confidence:95,dps,dpsError:1});
  const priceTime=new Date().toISOString();
  const quote=async()=>({prices:{},sourceUpdatedAt:priceTime,fetchedAt:priceTime});
  for(const o of options) o.candidate.variants[0].resolution={engine,metadataVersion:3,enhancements:{
    status:'verified',socketCount:0,socketColors:[0,0,0],socketBonusId:0,requiredProfessionId:0,requiredProfessionRank:0}};
  const measured=new Set();
  // Synthetic interaction is deliberately strongest for a low-level pair.
  const score=(a,b)=>10000+21*a+b+(a===2&&b===1?1000:0);
  Object.assign(context,{coverage:{discoveryComplete:true},market:{id:'fixture'},profileFingerprint:'fury',
    specSlug:'fury',currentBySlot:new Map(),armory:{equipment:{equipped_items:[]}},
    character:{level:90,region:'eu'},encounter:{fightLengthSeconds:120,targets:1},
    simulate:async selected=>{
      const ids=context.input.selectedSlots.map(slot=>selected.find(o=>o.candidate.slotType===slot)?.auctionId??0);
      assert.ok(!measured.has(ids.join(',')));
      measured.add(ids.join(','));
      return measure(score(...ids));
    }});
  context.simulate.concurrency=async()=>2;
  const expected=[];
  for(let a=0;a<=20;a++) for(let b=0;b<=20;b++){
    if(a!==b&&a+b<=30) expected.push(score(a,b));
  }
  expected.sort((a,b)=>b-a);
  let page,result,pages=0;
  const start=performance.now();
  do {
    const limit=measured.size+39;
    const run=await screenMarket(context,options,measure(10000),[],signal,quote,{
      previous:page,save:p=>{page=structuredClone(p);},shouldYield:()=>measured.size>=limit,
    });
    result=run.candidates.stage;
    assert.ok(++pages<20);
    assert.ok(page.cursor.pending.length<=2);
    assert.ok(page.best.length<=5);
  }while(result.marketProgress.processed!==result.marketProgress.positions);
  console.log({pages,elapsedMs:performance.now()-start,measured:measured.size,
    pageBytes:Buffer.byteLength(JSON.stringify(page)),peakKiB:process.resourceUsage().maxRSS});
  assert.equal(measured.size,expected.length);
  assert.deepEqual(result.recommendations.map(r=>r.simulation.dps),expected.slice(0,5));
});
