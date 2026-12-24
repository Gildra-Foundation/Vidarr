import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {hash} from 'node:crypto';
import {auctionGearResults,marketComparisonRows} from '../../../lib/wow/auctionGearResult.ts';
import {screenMarket} from '../../../lib/wow/auctionGearMarketFinal.ts';
import {mixedInput,screenMixed,confirmMixed} from '../../../scripts/mixed-market.mjs';
import {ownedRings} from '../../../scripts/owned-rings.mjs';

const read=name=>readFileSync(new URL('../../../../../standalone/retail-formulas/tests/owned_'+name+'.json',import.meta.url));
for(const name of ['fury','mage','hunter']){
  const raw=read(name),data=JSON.parse(raw);
  const {market,rows}=data;
  test('retained rings and market replacements compete for the same gem and scroll stock on '+name,async()=>{
    const report=JSON.parse(read(name+'_confirm'));
    assert.equal(hash('sha256',raw,'hex'),report.sourceSha256);
    const input=mixedInput(market,data,undefined,ownedRings(data));
    const screened=await screenMixed(input,6);
    assert.deepEqual(screened.finalists,report.finalists);
    assert.equal(input.seen.size,rows.length);
    assert.ok(!screened.reasons.has('configuration_limit'));
    const top=rows.map((r,i)=>i).slice(1).sort((a,b)=>rows[b].screen.dps-rows[a].screen.dps).slice(0,5);
    assert.deepEqual(screened.finalists.slice(0,5),top);
    const best=rows.reduce((b,r,i)=>r.reference.dps>rows[b].reference.dps?i:b,0);
    assert.ok(top.includes(best));
    const result=await confirmMixed(input,screened,async(i,n)=>report.runs.find(r=>r.i===i&&r.n===n));
    for(const key of ['runs','reasons','purchases','alternatives']) assert.deepEqual(result[key],report[key]);
    const assembly={purchases:[],marketFinalized:true,discoveryComplete:true,budgetCopper:market.budgetCopper,enhancementOptimization:result.stage};
    const visible=auctionGearResults(assembly);
    if(name==='fury'){
      assert.deepEqual(result.purchases,[best]);
      assert.equal(visible.length,1);
      assert.deepEqual(visible[0].purchases,[]);
      assert.equal(visible[0].totalCopper,12000);
      assert.equal(visible[0].enhancement.configuration.ownedChanges[0].slotType,'FINGER_2');
    }else{
      assert.deepEqual(visible,[]);
      assert.ok(result.alternatives.includes(best));
      assert.equal(marketComparisonRows(assembly,false).length,result.alternatives.length);
    }
  });
}

test('restart owned-only preview after one call and preserve the original installed effects',async()=>{
  const data=JSON.parse(read('fury'));
  data.market.auctions=[];
  data.rows=data.rows.filter(row=>!Object.keys(row.purchases).length);
  const input=mixedInput(data.market,data,undefined,ownedRings(data));
  const result=await screenMixed(input,1);
  assert.equal(result.pages[0].positions,'0');
  assert.equal(result.pages[0].pendingEnhancements,1);
  assert.ok(result.pages.length>=3);
  assert.equal(input.seen.size,4);
  assert.deepEqual(result.page.partial,{});
  assert.equal(result.finalists[0],3);
});

test('one simulation per page also resumes the primary market ring and the other hand',async()=>{
  const data=JSON.parse(read('mage'));
  const {context,options,baseline,quote,seen}=mixedInput(data.market,data,undefined,ownedRings(data));
  let page,result;
  const leader=options.find(o=>o.candidate.slotType==='FINGER_1');
  for(let n=0;n<40;n++){
    const goal=seen.size+1;
    result=await screenMarket(context,options,baseline,[[leader.id]],new AbortController().signal,quote,{
      previous:page,save:p=>{page=structuredClone(p);},shouldYield:()=>seen.size>=goal});
    const p=result.candidates.stage.marketProgress;
    if(!p.pendingEnhancements&&p.processed===p.positions)break;
  }
  assert.equal(seen.size,data.rows.length);
  assert.equal(page.cursor.pending.length,0);
  assert.deepEqual(page.partial,{});
  assert.equal(page.best.length,5);
});

test('a sold second scroll removes all two-scroll receipts on a resumed market',async()=>{
  const data=JSON.parse(read('mage'));
  const initial=await screenMixed(mixedInput(data.market,data,undefined,ownedRings(data)));
  data.market.regional.auctions=data.market.regional.auctions.filter(l=>l.id!==702);
  data.rows=data.rows.filter(r=>r.quantities['243957']!==2);
  const input=mixedInput(data.market,data,undefined,ownedRings(data));
  const updated=await screenMixed(input,4,initial.page);
  assert.equal(input.seen.size,data.rows.length);
  assert.notDeepEqual(initial.page.prices,updated.page.prices);
  for(const row of updated.page.best) input.index(row);
});

test('a late commodity shortage withdraws an otherwise confirmed owned upgrade',async()=>{
  const data=JSON.parse(read('fury'));
  const report=JSON.parse(read('fury_confirm'));
  const input=mixedInput(data.market,data,undefined,ownedRings(data));
  const screened=await screenMixed(input,6);
  input.quote=async()=>{
    const now=new Date().toISOString();
    return {fetchedAt:now,sourceUpdatedAt:now,prices:{}};
  };
  const result=await confirmMixed(input,screened,async(i,n)=>report.runs.find(r=>r.i===i&&r.n===n));
  assert.deepEqual(result.purchases,[]);
  assert.deepEqual(result.alternatives,[]);
  assert.ok(result.stage.reasons.includes('purchase_quote_changed'));
});
