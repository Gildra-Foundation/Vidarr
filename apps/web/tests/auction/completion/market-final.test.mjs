import test from 'node:test';
import assert from 'node:assert/strict';
import {auctionGearResults} from '../../../lib/wow/auctionGearResult.ts';
import {finalizeMarket} from '../../../lib/wow/auctionGearMarketFinal.ts';
import {enhancedAssemblyResult} from '../reliability/ui-fixtures.ts';

function finalResult() {
  const result=enhancedAssemblyResult('ready');
  result.marketFinalized=true;
  result.enhancementMode='enhanced';
  result.exhaustiveComplete=false;
  result.enhancementOptimization.recommendations[0].simulation.iterations=750;
  return result;
}
test('market decision excludes the unverified bare leader and requires full discovery',()=>{
  const result=finalResult();
  assert.deepEqual(auctionGearResults(result).map(r=>r.key),['enhanced:synthetic-full']);
  result.discoveryComplete=false;
  assert.deepEqual(auctionGearResults(result),[]);
});
test('unpriced, noisy and low-iteration recommendations never become shopping decisions',()=>{
  for (const change of [
    row=>{row.configuration.totalCopper=null;},
    row=>{row.simulation.iterations=100;},
    row=>{row.comparison.uncertainty.significant=false;},
    row=>{row.comparison.deltaDps=-1;},
  ]) {
    const result=finalResult();
    change(result.enhancementOptimization.recommendations[0]);
    assert.deepEqual(auctionGearResults(result),[]);
  }
});
test('early discovery cannot launch the verification pass',async()=>{
  await assert.rejects(finalizeMarket({coverage:{discoveryComplete:false}},[],{},[],new AbortController().signal),/search_not_ready/);
});
