import test from 'node:test';
import assert from 'node:assert/strict';
import { resolveAuctionVariants } from '../../../lib/wow/auctionVariantResolver.ts';

test('only verified public item facts survive repricing and identical searches',async t=>{
  const expectedEngine='SimulationCraft A';
  const offer={itemId:42,bonusIds:[],contextId:0,modifiers:[],auctionId:3,buyoutCopper:1,quantity:1};
  let calls=0,engine=expectedEngine,error;
  t.mock.method(globalThis,'fetch',async(_url,init)=>{
    calls++;
    const variants=JSON.parse(init.body).variants.map(({key,change})=>({key,itemId:change.itemId,itemLevel:10,stats:{haste:5},error}));
    return Response.json({engine,variants},{headers:{'x-gildra-engine':'simulationcraft'}});
  });
  const run=(opts={},changes={},slot='head')=>resolveAuctionVariants({
    expectedEngine,spec:'warrior_fury',characterLevel:81,signal:new AbortController().signal,
    offers:[{offer:{...offer,...changes},slot}],...opts});
  const first=await run();
  first.variants.values().next().value.stats.haste=99;
  const second=await run({},{auctionId:4,buyoutCopper:77});
  assert.equal(second.variants.values().next().value.stats.haste,5);
  assert.equal(calls,1);
  await run({spec:'other'}); await run({characterLevel:82}); await run({}, {},'feet');
  await run({},{bonusIds:[22]}); await run({expectedEngine:undefined});
  assert.equal(calls,6);
  await assert.rejects(run({signal:AbortSignal.abort()}));
  engine='SimulationCraft B';
  await assert.rejects(run({},{itemId:99}),/simulation_version_changed/);
  error='unsupported';
  await run({expectedEngine:engine}); await run({expectedEngine:engine});
  assert.equal(calls,9);
  error=undefined;
  await run({expectedEngine:engine}); await run({expectedEngine:engine});
  assert.equal(calls,10);
  t.mock.method(Date,'now',()=>Date.parse('2099-01-01'));
  await run({expectedEngine:engine});
  assert.equal(calls,11);
});
