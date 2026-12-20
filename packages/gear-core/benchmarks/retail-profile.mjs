/** Optional --import for retail-simc.mjs. Instrument only the local bridge
 * in this benchmark process. Input bytes count the actual copies into WASM,
 * without charging retained immutable tables on every cursor movement. */
import assert from "node:assert/strict";
import {register} from "node:module";

if (!import.meta.url.endsWith("?loader")) {
  register(import.meta.url+"?loader");
  globalThis.gearTraffic={};
}

export async function load(url,context,next) {
  const result=await next(url,context);
  if (!url.endsWith("/apps/web/lib/wow/auctionGearCore.ts")) return result;
  let source=Buffer.from(result.source).toString();
  function insert(marker,code) {
    assert.equal(source.split(marker).length,2,"Unknown bridge format at "+marker);
    source=source.replace(marker,code+marker);
  }
  insert("  const size = input.length + cursor.length + capacity;",`
  const startedAt=performance.now();
  const stats=globalThis.gearTraffic[op]??={calls:0,input:0,output:0,reuse:0,wall:0,wasm:0};
  stats.calls++;
  `);
  const reuse=source.includes("if (!existing) view.set(input);")?"!!existing":"false";
  insert("    const n = api.gear_run",`
    const reused=${reuse};
    stats.reuse+=Number(reused);
    stats.input+=8*(cursor.length+(reused?0:input.length));
    const nativeStart=performance.now();
  `);
  insert("    if (n < 0 || n > capacity)",`
    stats.wasm+=performance.now()-nativeStart;
    stats.output+=8*n;
  `);
  const match=source.match(/function run\(api: Kernel,[\s\S]*?\n\}/);
  assert(match,"Unknown run() boundary");
  assert(match[0].includes("} finally {"));
  source=source.replace(match[0],match[0].replace("} finally {","} finally { stats.wall+=performance.now()-startedAt;"));
  return {...result,source};
}
