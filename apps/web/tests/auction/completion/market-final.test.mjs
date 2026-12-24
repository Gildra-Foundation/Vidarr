import test from 'node:test';
import assert from 'node:assert/strict';
import {auctionGearResults,marketTraversalProgress} from '../../../lib/wow/auctionGearResult.ts';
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

test('market decisions accept exact confirmation precision and reject intermediate counts',()=>{
  const result=finalResult();
  for(const n of [750,1999,2000,2001]){
    result.enhancementOptimization.recommendations[0].simulation.iterations=n;
    assert.equal(auctionGearResults(result).length,Number(n===750||n===2000));
  }
});

test('market progress stays exact and distinct from exhaustive completion',()=>{
  const result=finalResult();
  assert.equal(marketTraversalProgress(result),undefined);
  const progress=result.enhancementOptimization.marketProgress={
    positions:'18446744073709551618',processed:'18446744073709551617',pending:1,evaluated:2};
  assert.equal(marketTraversalProgress(result).remaining,1n);
  progress.processed=progress.positions;
  assert.equal(marketTraversalProgress(result).remaining,0n);
  assert.equal(result.exhaustiveComplete,false);
  for(const invalid of ['-1','1e20','18446744073709551619',null]){
    progress.processed=invalid;
    assert.equal(marketTraversalProgress(result),undefined);
  }
});
