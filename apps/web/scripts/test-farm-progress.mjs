import {foreverProgressId,isForeverRollId} from "../lib/wow/gear/foreverProgress.ts";
import assert from "node:assert/strict";
import {mkdtempSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {randomUUID} from "node:crypto";
import {progressStore} from "../lib/wow/gear/progress.ts";
const dir=mkdtempSync(tmpdir()+"/gear-");
process.env.GILDRA_AUCTION_STATE_DIR=dir;
process.env.AUTH_SECRET=randomUUID();
try {
  const a=progressStore("a","retail","same"), b=progressStore("a","retail","same");
  const stale=b.read();
  const saved=a.change(10,true,a.read().version);
  assert.deepEqual(b.read().done,[10]);
  assert.equal(b.change(11,true,stale.version).conflict,true);
  for (const other of [progressStore("b","retail","same"),progressStore("a","forever","same"),progressStore("a","retail","other")]) {
    assert.deepEqual(other.read().done,[]);
    assert.equal(other.change(10,true,saved.version).conflict,true);
  }
  b.change(10,false,b.read().version);
  assert.deepEqual(a.read().done,[]);
  assert.equal(a.change(10,true,stale.version).conflict,true);
  assert.throws(()=>a.change(-1,true,saved.version));
  const visit={id:"dire-maul",seconds:600,drops:[20],tracked:[20,21]};
  const v=a.read().version;
  a.change(undefined,undefined,v,visit);
  assert.deepEqual(b.read().visits,[visit]);
  assert.equal(b.change(undefined,undefined,v,"undo").conflict,true);
  assert.deepEqual(progressStore("a","forever","same").read().visits,[]);
  assert.deepEqual(progressStore("b","retail","same").read().visits,[]);
  for (const change of [{seconds:-1},{tracked:[]},{drops:[999]},{id:"../private"}])
    assert.throws(()=>a.change(undefined,undefined,b.read().version,{...visit,...change}));
  b.change(15,true,b.read().version);
  assert.deepEqual(a.read().visits,[visit]);
  a.change(undefined,undefined,b.read().version,"undo");
  assert.deepEqual(b.read().visits,[]);
  assert.deepEqual(b.read().done,[15]);
  const f=progressStore("a","forever","same"),device=progressStore("a","forever","same");
  const pair=[12718,12719].map(randomSuffix=>foreverProgressId({id:9461,randomSuffix}));
  assert.equal(foreverProgressId({id:9461}),9461);
  assert(pair.every(isForeverRollId));
  assert.equal(new Set([...pair,9461,foreverProgressId({id:9462,randomSuffix:12718})]).size,4);
  for(const id of [2**31,2**31+1,2**31+65536,2**48,NaN])assert.throws(()=>f.change(id,true,f.read().version));
  for(const randomSuffix of [1.5,-1,65536])assert.equal(foreverProgressId({id:9461,randomSuffix}),undefined);
  device.change(pair[0],true,device.read().version);
  assert.deepEqual(f.read().done,[pair[0]]);
  assert.throws(()=>a.change(pair[0],true,a.read().version));
  const run={...visit,tracked:pair,drops:[pair[1]]};
  assert.throws(()=>a.change(undefined,undefined,a.read().version,run));
  f.change(undefined,undefined,f.read().version,run);
  assert.deepEqual(device.read().visits,[run]);
  console.log("PASS specific Forever rolls have distinct progress across devices and cannot enter Retail");
  console.log("PASS progress isolation, stale update, cross-device add/remove and replay rejection");
} finally {rmSync(dir,{recursive:true,force:true});}
