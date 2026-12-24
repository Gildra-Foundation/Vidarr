import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {hash} from 'node:crypto';
import {auctionGearResults,marketComparisonRows} from '../../../lib/wow/auctionGearResult.ts';
import {mixedInput,screenMixed,confirmMixed} from '../../../scripts/mixed-market.mjs';

const read=name=>readFileSync(new URL('../../../../../standalone/retail-formulas/tests/mixed_'+name+'.json',import.meta.url));
for(const spec of ['fury','arms','frost']) test('mixed market from auction lots through SimC confirmation for '+spec,async()=>{
  const market=JSON.parse(read('lots')),raw=read(spec),data=JSON.parse(raw);
  const report=JSON.parse(read(spec+'_confirm'));
  assert.equal(hash('sha256',raw,'hex'),report.sourceSha256);
  const input=mixedInput(market,data);
  assert.deepEqual(input.intake,{total:8,battlePets:0,bidOnly:1});
  assert.equal(input.options.some(o=>o.id==='301:OFF_HAND'),spec==='fury');
  const screened=await screenMixed(input,12);
  assert.equal(input.seen.size,data.rows.length);
  assert.deepEqual(screened.finalists,report.finalists);
  const best=data.rows.reduce((b,r,i)=>r.reference.dps>data.rows[b].reference.dps?i:b,0);
  assert.ok(screened.finalists.slice(0,5).includes(best));
  const result=await confirmMixed(input,screened,async(i,n)=>report.runs.find(r=>r.i===i&&r.n===n));
  assert.deepEqual(result.runs,report.runs);
  assert.deepEqual(result.reasons,report.reasons);
  assert.deepEqual(result.purchases,report.purchases);
  assert.deepEqual(result.purchases,[]);
  assert.ok(result.alternatives.includes(best));
  const assembly={marketFinalized:true,discoveryComplete:true,budgetCopper:market.budgetCopper,
    enhancementOptimization:result.stage};
  assert.deepEqual(auctionGearResults(assembly),[]);
  assert.equal(marketComparisonRows(assembly,false).length,result.alternatives.length);
  assert.deepEqual(marketComparisonRows(assembly,true),[]);
  for(const change of [
    a=>{a.discoveryComplete=false;},
    a=>{a.budgetCopper=1;},
    a=>a.enhancementOptimization.reasons.push('purchase_quote_changed'),
    a=>{a.enhancementOptimization.comparablePurchases[0].simulation.iterations=750;},
    a=>{a.enhancementOptimization.comparablePurchases[0].comparison.uncertainty.significant=false;},
  ]){
    const altered=structuredClone(assembly);
    change(altered);
    assert.deepEqual(marketComparisonRows(altered,false),[]);
  }
  const costs=result.alternatives.map(i=>data.rows[i].cost);
  assert.deepEqual(costs,costs.slice().sort((a,b)=>a-b));
  console.log({spec,alternatives:result.alternatives,costs});
});

import {createAuctionGearMechanicalCache} from '../../../lib/wow/auctionGearMechanicalCache.ts';

for(const spec of ['fury','arms','frost']) test('refresh sold boots, depleted gems and changed weapon price for '+spec,async()=>{
  const market=JSON.parse(read('lots')),data=JSON.parse(read(spec));
  const cache=createAuctionGearMechanicalCache().scoped('mixed-fixture');
  const original=mixedInput(market,data,cache);
  const initial=await screenMixed(original);
  assert.equal(original.reuse.misses,data.rows.length-1);
  // Only remove stock or increase prices, so the new domain is contained
  // in the measured domain. Auction 306 has the identical boots variant.
  market.auctions=market.auctions.filter(l=>l.id!==302);
  market.auctions.find(l=>l.id===301).buyout+=5000;
  market.regional.auctions=[];
  const repriced=[];
  for(const row of data.rows){
    if(row.gem) continue;
    const purchases={...row.purchases};
    if(purchases.FEET===302) purchases.FEET=306;
    const cost=Object.values(purchases).reduce((s,id)=>s+market.auctions.find(l=>l.id===id).buyout,0);
    if(cost<=market.budgetCopper) repriced.push({...row,purchases,cost});
  }
  const input=mixedInput(market,{...data,rows:repriced},cache);
  const updated=await screenMixed(input,12,initial.page);
  assert.notEqual(initial.page.identity,updated.page.identity);
  assert.equal(input.seen.size,repriced.length);
  assert.equal(input.reuse.misses,0);
  assert.equal(input.reuse.hits,repriced.length-1);
  const expected=repriced.map((r,i)=>i).slice(1).sort((a,b)=>repriced[b].screen.dps-repriced[a].screen.dps).slice(0,5);
  assert.deepEqual(updated.finalists.slice(0,5),expected);
  console.log({spec,remaining:repriced.length,...input.reuse});
});
