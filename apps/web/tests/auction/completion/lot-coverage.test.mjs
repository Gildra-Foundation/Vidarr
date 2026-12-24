import assert from "node:assert/strict";
import { test } from "node:test";
import { deserialize, serialize } from "node:v8";
import { harness, offer, record, market } from "../reliability/market-harness.mjs";

function check(h, state, expected, complete) {
  const coverage = h.discovery.auctionGearDiscoveryCoverage(state);
  const lots = {overBudget: 0, matched: 0, pending: 0, nonGear: 0, ineligible: 0, missingCatalog: 0,
    unclassified: 0, eligibilityUnknown: 0, referenceFailed: 0, variantFailed: 0, unsupported: 0, ...expected};
  assert.deepEqual({...coverage.lots}, lots);
  assert.equal(coverage.balanced, true);
  assert.equal(coverage.dataComplete, complete);
  assert.equal(Object.values(lots).reduce((a,b) => a+b, 0), state.snapshotLots);
  return coverage;
}

test("physical lot partition follows catalog batches, a durable resume, sales and relisting", async () => {
  const h = await harness();
  const api = h.discovery;
  const snapshot = market([offer(), {...offer(1,2), quantity: 3}, offer(2,3),
    {...offer(1,4), buyoutCopper: 1001}, {...offer(1,5), modifiers: [{type: 71,value: 1}]}]);
  let d = api.createAuctionGearDiscovery(snapshot,1000);
  const blocked = {overBudget: 1, unsupported: 1};
  check(h,d,{...blocked,pending:3},false);
  for (let i=0;i<2;i++) {
    await api.advanceAuctionGearDiscovery(d,{...h.discoveryInput,maxSteps:1});
    check(h,d,{...blocked,pending:3},false);
  }
  d = deserialize(serialize(d));
  await api.advanceAuctionGearDiscovery(d,h.discoveryInput);
  const seen = check(h,d,{...blocked,matched:3},false);
  assert.equal(seen.variantsResolved,2);
  api.refreshAuctionGearDiscovery(d,market([]));
  const sold = check(h,d,{},true);
  assert.equal(sold.itemsTotal,0);
  assert.equal(sold.itemsScanned,0);
  assert.equal(sold.itemsDetailed,0);
  api.refreshAuctionGearDiscovery(d,market([offer(1,9),offer(3,10)]));
  check(h,d,{matched:1,pending:1},false);
  await api.advanceAuctionGearDiscovery(d,h.discoveryInput);
  check(h,d,{matched:2},true);
  d.budgetCopper=99;
  api.refreshAuctionGearDiscovery(d,snapshot);
  check(h,d,{overBudget:5},true);
});

test("unknown requirements and failed variant proofs stay distinct from proven exclusions", async () => {
  const entity = record();
  entity.tooltip.blocks.push({type:"item_requirements",required_skill_id:164});
  for (const [options, metadata, reason, complete] of [
    [{entity}, {}, "eligibilityUnknown", false],
    [{availableReference:false}, {}, "referenceFailed", false],
    [{reference: {offer: offer(),itemLevel:100,requiredLevel:90,stats:[]}}, {requiredLevel: 90}, "ineligible", true],
    [{repository:{gearEntityDetails:async()=>[]}}, {}, "missingCatalog", false],
  ]) {
    const h = await harness(options);
    h.state.nativeMetadata = metadata;
    const d=h.discovery.createAuctionGearDiscovery(market([offer(2,1),offer(2,2)]),1000);
    await h.discovery.advanceAuctionGearDiscovery(d,h.discoveryInput);
    check(h,d,{[reason]:2},complete);
  }
});

test("a missing queue entry cannot prove that a lot is ineligible", async () => {
  const h = await harness();
  const d=h.discovery.createAuctionGearDiscovery(h.state.market,1000);
  d.itemCursor=d.itemIds.length;
  check(h,d,{unclassified:1},false);
  d.offers.clear();
  const broken=h.discovery.auctionGearDiscoveryCoverage(d);
  assert.equal(broken.balanced,false);
  assert.equal(broken.dataComplete,false);
});

test("nongear is classified even when a modifier is unsupported, with no native probe", async () => {
  const entity = record();
  entity.tooltip.blocks[0].class_id = 19;
  const h = await harness({entity});
  const d = h.discovery.createAuctionGearDiscovery(market([offer(),{...offer(1,2),modifiers:[{type:71,value:1}]}]),1000);
  await h.discovery.advanceAuctionGearDiscovery(d,h.discoveryInput);
  check(h,d,{nonGear:2},true);
  assert.equal(h.state.variantCalls,0);
});

test("a new variant can fail after another variant of its item passed verification", async () => {
  const h = await harness();
  const d = h.discovery.createAuctionGearDiscovery(h.state.market,1000);
  await h.discovery.advanceAuctionGearDiscovery(d,h.discoveryInput);
  h.state.nativeMetadata = {error:"unknown_effect"};
  h.discovery.refreshAuctionGearDiscovery(d,market([offer(),offer(2,2),offer(2,3)]));
  await h.discovery.advanceAuctionGearDiscovery(d,h.discoveryInput);
  check(h,d,{matched:1,variantFailed:2},false);
  h.discovery.refreshAuctionGearDiscovery(d,market([offer()]));
  check(h,d,{matched:1},true);
});

test("the raw provider count must reconcile even on a reused offer index", async () => {
  const h = await harness();
  const api = h.discovery;
  const snapshot = {...h.state.market, intake:{total:4, battlePets:2, bidOnly:1}};
  const d = api.createAuctionGearDiscovery(snapshot,1000);
  await api.advanceAuctionGearDiscovery(d,h.discoveryInput);
  assert.equal(check(h,d,{matched:1},true).sourceBalanced,true);
  api.refreshAuctionGearDiscovery(d,{...snapshot,intake:{...snapshot.intake,total:5}});
  const report = api.auctionGearDiscoveryCoverage(d);
  assert.equal(report.sourceBalanced,false);
  assert.equal(report.balanced,false);
  assert.equal(report.dataComplete,false);
});
