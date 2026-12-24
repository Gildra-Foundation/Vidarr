import test from 'node:test';
import assert from 'node:assert/strict';
import {gearDomain} from '../../../lib/wow/auctionGearCore.ts';

test('market order visits every assignment exactly once, alternating affordable search priorities',()=>{
  const domain=gearDomain([4,1,7,5]);
  const all=new Set();
  for(let i=0n;i<105n;++i){
    const digits=domain.marketPosition(i);
    all.add(domain.ordinal(digits));
    if(i>0n&&i<=24n) assert.equal(digits.filter(Boolean).length===1,i%2n===1n);
  }
  assert.equal(all.size,105);
  assert.deepEqual(domain.marketPosition(1n),[1,0,0,0]);
  assert.deepEqual(domain.marketPosition(3n),[0,0,1,0]);
  assert.deepEqual(domain.marketPosition(5n),[0,0,0,1]);
});

test('direct access survives JSON checkpoints beyond JS safe integer precision',()=>{
  const domain=gearDomain(Array(16).fill(1001));
  const last=BigInt(domain.count)-1n;
  assert.ok(last>2n**64n);
  const position=domain.marketPosition(BigInt(JSON.parse(JSON.stringify(last.toString()))));
  assert.equal(position.length,16);
  assert.ok(position.includes(1000));
  assert.notDeepEqual(position,domain.marketPosition(last-1n));
  for (const invalid of [-1n,last+1n]) assert.throws(()=>domain.marketPosition(invalid),/invalid_search_checkpoint/);
});
