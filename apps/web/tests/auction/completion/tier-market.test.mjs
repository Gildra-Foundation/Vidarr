import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {hash} from 'node:crypto';
import {marketTierSeeds} from '../../../lib/wow/auctionGearMarketFinal.ts';
import {createAuctionGearMechanicalCache} from '../../../lib/wow/auctionGearMechanicalCache.ts';
import {mixedInput,screenMixed,confirmMixed} from '../../../scripts/mixed-market.mjs';

const read=name=>readFileSync(new URL('../../../../../standalone/retail-formulas/tests/tier_'+name+'.json',import.meta.url));
for(const name of ['mage','rogue','hunter']){
  const raw=read(name),data=JSON.parse(raw);
  const {market,rows}=data;
  test('tier thresholds and newly available lots for '+name,async()=>{
    const cache=createAuctionGearMechanicalCache().scoped(name);
    const old=structuredClone(market);
    const incoming=id=>id===503||id===504;
    old.auctions=old.auctions.filter(l=>!incoming(l.id));
    const previous=rows.filter(row=>!Object.values(row.purchases).some(incoming));
    const start=mixedInput(old,{...data,rows:previous},cache);
    assert.deepEqual(marketTierSeeds(start.context,start.options),[]);
    const initial=await screenMixed(start);
    assert.equal(start.reuse.misses,previous.length-1);
    const input=mixedInput(market,data,cache);
    const {context,options}=input;
    const proposals=changes=>marketTierSeeds({...context,input:{...context.input,...changes}},options)
      .map(set=>set.map(o=>o.auctionId));
    assert.deepEqual(proposals({}),[[503]]);
    assert.deepEqual(proposals({selectedSlots:['LEGS']}),[[504]]);
    assert.deepEqual(proposals({budgetCopper:34999}),[]);
    const expanded=await screenMixed(input,6,initial.page);
    assert.notEqual(expanded.page.identity,initial.page.identity);
    assert.equal(input.seen.size,rows.length);
    assert.deepEqual(rows[Array.from(input.seen)[1]].purchases,{HANDS:503});
    assert.equal(input.reuse.hits,previous.length-1);
    assert.equal(input.reuse.misses,rows.length-previous.length);
    const top=rows.map((r,i)=>i).slice(1).sort((a,b)=>rows[b].screen.dps-rows[a].screen.dps).slice(0,5);
    assert.deepEqual(expanded.finalists.slice(0,5),top);
    console.log({name,...input.reuse,top});
  });
  test('equipping the fourth piece invalidates the previous profile and permits losing the bonus for '+name,async()=>{
    const cache=createAuctionGearMechanicalCache().scoped(name);
    const original=mixedInput(market,data,cache);
    const before=await screenMixed(original);
    const after=structuredClone(data);
    const gloves=market.auctions.find(l=>l.id===503);
    after.loadout.HANDS=data.catalog[gloves.item.id];
    after.sha256=hash('sha256',JSON.stringify([data.sha256,after.loadout]),'hex');
    // Keep the new gloves fixed. Reuse measured rows as an oracle only for
    // purchases that are identical with this pair of gloves already owned.
    after.market.auctions=market.auctions.filter(l=>![503,505].includes(l.id));
    after.market.budgetCopper-=gloves.buyout;
    after.rows=after.rows.filter(r=>r.purchases.HANDS===503);
    for(const r of after.rows){
      delete r.purchases.HANDS;
      r.cost-=gloves.buyout;
    }
    const updated=mixedInput(after.market,after,cache);
    assert.deepEqual(marketTierSeeds(updated.context,updated.options),[]);
    const result=await screenMixed(updated,6,before.page);
    assert.notEqual(result.page.identity,before.page.identity);
    assert.equal(updated.reuse.hits,0);
    assert.equal(updated.reuse.misses,after.rows.length-1);
    const loss=after.rows.findIndex(r=>r.purchases.CHEST&&!r.purchases.LEGS&&!r.purchases.SHOULDER);
    assert.ok(updated.seen.has(loss));
    assert.ok(after.rows[loss].reference.dps<after.rows[0].reference.dps);
  });
  test('independent tier finalists for '+name,async()=>{
    const report=JSON.parse(read(name+'_confirm'));
    assert.equal(hash('sha256',raw,'hex'),report.sourceSha256);
    const input=mixedInput(market,data);
    const screened=await screenMixed(input,6);
    assert.deepEqual(screened.finalists,report.finalists);
    const best=rows.reduce((b,r,i)=>r.reference.dps>rows[b].reference.dps?i:b,0);
    assert.ok(screened.finalists.slice(0,5).includes(best));
    const result=await confirmMixed(input,screened,async(i,n)=>report.runs.find(r=>r.i===i&&r.n===n));
    for(const key of ['runs','reasons','purchases','alternatives']) assert.deepEqual(result[key],report[key]);
    assert.ok([...result.purchases,...result.alternatives].includes(best));
  });
}
