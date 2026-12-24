import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {hash} from 'node:crypto';
import {screenMarket} from '../../../lib/wow/auctionGearMarketFinal.ts';
import {mixedInput,screenMixed,confirmMixed} from '../../../scripts/mixed-market.mjs';
import {ownedRings} from '../../../scripts/owned-rings.mjs';

const read=(suffix,name='hunter')=>readFileSync(new URL('../../../../../standalone/retail-formulas/tests/depth_'+name+suffix+'.json',import.meta.url));
const raw=read(''),data=JSON.parse(raw);
const inputFor=d=>mixedInput(d.market,d,undefined,ownedRings(d));
const signal=new AbortController().signal;
const top=indices=>indices.filter(Boolean).sort((a,b)=>data.rows[b].screen.dps-data.rows[a].screen.dps).slice(0,5);

test('large enhancement pass agrees with exhaustive SimC enumeration on both rings',async()=>{
  const report=JSON.parse(read('_confirm'));
  assert.equal(report.sourceSha256,hash('sha256',raw,'hex'));
  const input=inputFor(data);
  const started=performance.now();
  const result=await screenMixed(input,17);
  const ms=performance.now()-started;
  const split=result.pages.find(p=>p.pendingEnhancements&&p.processed===p.positions&&!p.expanding);
  assert.ok(split&&split.seen<data.rows.length);
  assert.equal(result.pages.at(-1).expanding,true);
  assert.equal(result.pages.at(-1).pendingEnhancements,undefined);
  assert.equal(input.seen.size,data.rows.length);
  assert.equal(Object.keys(result.page.partial).length,0);
  assert.equal(result.page.best.length,5);
  assert.ok(!result.reasons.has('market_enhancements_pending'));
  assert.ok(!result.reasons.has('configuration_limit'));
  assert.deepEqual(result.finalists.slice(0,5),top([...input.seen]));
  assert.deepEqual(result.finalists,report.finalists);
  const initial=JSON.parse(read('_initial'));
  assert.equal(initial.sourceSha256,report.sourceSha256);
  assert.deepEqual(initial.finalists,result.finalists.slice(0,5));
  const winner=data.rows.reduce((best,row,i)=>row.reference.dps>data.rows[best].reference.dps?i:best,0);
  assert.ok(!initial.finalists.includes(winner),'preserve evidence of the original top-five miss');
  assert.ok(result.finalists.includes(winner));
  assert.ok(result.finalists.length<=10);
  assert.ok(report.alternatives.includes(winner));
  assert.deepEqual(report.purchases,[]);
  for(const extra of result.finalists.slice(5)){
    assert.ok(result.page.sampleLeaders.some(row=>input.index(row)===extra));
    const a=data.rows[result.finalists[0]].screen,b=data.rows[extra].screen;
    assert.ok(a.dps-b.dps<=2*Math.hypot(a.se,b.se));
  }
  const confirmation=await confirmMixed(input,result,async(i,n)=>report.runs.find(r=>r.i===i&&r.n===n));
  for(const key of ['runs','reasons','purchases','alternatives']) assert.deepEqual(confirmation[key],report[key]);
  console.log({ms,pages:result.pages.length,screened:split.seen,first:top([...input.seen].slice(0,split.seen)),
    finalists:result.finalists,peakKiB:process.resourceUsage().maxRSS});
});

test('second pass stays resumable with no equipment lots and obeys shared stock',async()=>{
  const d=structuredClone(data);
  d.market.auctions=[];
  // Synthetic empty sockets and no scroll on either finger, so both axes
  // have four gem choices and three enchant choices including retention.
  const input=inputFor(d);
  const {context,options,baseline,quote}=input;
  for(const ring of context.armory.equipment.equipped_items){
    ring.enchantments=[];
    delete ring.sockets[0].item;
  }
  const seen=new Set();
  context.simulate=async(picks,_signal,owned)=>{
    assert.deepEqual(picks,[]);
    const key=['FINGER_1','FINGER_2'].map(slot=>{
      const edit=owned.find(o=>o.slotType===slot);
      return [edit?.gems[0]?.itemId??0,edit?.enchantId??0];
    });
    const text=JSON.stringify(key);
    assert.ok(!seen.has(text));
    seen.add(text);
    assert.ok(key[0][0]!==240904||key[1][0]!==240904);
    return {...baseline,dps:baseline.dps+(key[0][0]===240908&&key[1][1]===7995?500:5)};
  };
  let page,result;
  for(let turn=0;turn<30;turn++){
    const limit=seen.size+9;
    result=await screenMarket(context,options,baseline,[],signal,quote,{
      previous:page,save:p=>{page=structuredClone(p);},shouldYield:()=>seen.size>=limit});
    const p=result.candidates.stage.marketProgress;
    assert.equal(p.positions,'0');
    if(!p.pendingEnhancements)break;
  }
  assert.ok(result.candidates.stage.marketProgress.expanding);
  assert.equal(seen.size,4*3*4*3-3*3-1);
  assert.equal(page.best[0].simulation.dps,baseline.dps+500);
  assert.deepEqual(page.partial,{});
});

test('an inventory change between passes abandons the old sample and its cursor',async()=>{
  const {context,options,baseline,quote}=inputFor(data);
  let page;
  const run=await screenMarket(context,options,baseline,[],signal,quote,{save:p=>{page=p;}});
  assert.ok(run.reasons.has('market_enhancements_pending'));
  assert.equal(page.expanding,true);
  const changed=structuredClone(data);
  changed.market.regional.auctions=changed.market.regional.auctions.filter(l=>l.item.id!==240904);
  changed.rows=changed.rows.filter(r=>!r.quantities['240904']);
  const input=inputFor(changed);
  const result=await screenMixed(input,19,page);
  assert.ok(!result.page.expanding);
  assert.equal(input.seen.size,changed.rows.length);
  assert.ok(result.page.best.every(r=>r.configuration.consumables.every(c=>c.itemId!==240904)));
});

test('common seeds preserve a fifth-place tie without merging physical ring edits',async()=>{
  const d=structuredClone(data);
  const paired=JSON.parse(read('_paired'));
  assert.equal(paired.sourceSha256,hash('sha256',raw,'hex'));
  d.rows.forEach((row,i)=>row.screen=paired.scores[i]);
  const input=inputFor(d);
  const screened=await screenMixed(input,17);
  assert.equal(input.seen.size,d.rows.length);
  const best=d.rows.reduce((b,row,i)=>row.reference.dps>d.rows[b].reference.dps?i:b,0);
  const boundary=d.rows[screened.finalists[4]].screen.dps;
  assert.equal(boundary,d.rows[best].screen.dps);
  assert.equal(d.rows.filter(r=>r.screen.dps===boundary).length,2);
  assert.deepEqual(screened.finalists.slice(0,5),[120,150,177,88,180]);
  for(const [a,b] of [[120,150],[180,123],[183,153]]){
    assert.deepEqual(d.rows[a].screen,d.rows[b].screen);
    assert.notDeepEqual(d.rows[a].gear,d.rows[b].gear);
  }
});

for (const name of ['mage', 'fury']) {
  test(`replay every ring purchase and native final for ${name}`, async () => {
    const source = read('', name);
    const domain = JSON.parse(source);
    const report = JSON.parse(read('_confirm', name));
    assert.equal(report.sourceSha256, hash('sha256', source, 'hex'));
    const input = inputFor(domain);
    const result = await screenMixed(input, 17);
    assert.equal(input.seen.size, domain.rows.length);
    assert.deepEqual(result.finalists, report.finalists);
    assert.ok(result.finalists.length <= 10);
    const leaders = result.page.sampleLeaders.map(input.index);
    for (const i of result.finalists.slice(5)) {
      assert.ok(leaders.includes(i));
      const a = domain.rows[result.finalists[0]].screen;
      const b = domain.rows[i].screen;
      assert.ok(a.dps - b.dps <= 2 * Math.hypot(a.se, b.se));
    }
    const final = await confirmMixed(input, result, async (i, n) =>
      report.runs.find(r => r.i === i && r.n === n));
    for (const key of ['runs', 'reasons', 'purchases', 'alternatives']) {
      assert.deepEqual(final[key], report[key]);
    }
    const best = domain.rows.reduce((b, row, i) =>
      row.reference.dps > domain.rows[b].reference.dps ? i : b, 0);
    console.log({name, best, leaders, topFive: result.finalists.slice(0, 5).includes(best),
      confirmed: result.finalists.includes(best),
      retained: [...final.purchases, ...final.alternatives].includes(best)});
  });
}
