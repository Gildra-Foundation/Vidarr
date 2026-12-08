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
  console.log("PASS progress isolation, stale update, cross-device add/remove and replay rejection");
} finally {rmSync(dir,{recursive:true,force:true});}
