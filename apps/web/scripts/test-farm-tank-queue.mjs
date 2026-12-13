import assert from "node:assert/strict";
import {setImmediate as tick} from "node:timers/promises";
import {fetchTankSample} from "../lib/wow/gearFarm/tankQueue.ts";

const original = globalThis.fetch;
const run = (body, capacity = 2, signal = new AbortController().signal) =>
  fetchTankSample("http://127.0.0.1/simulation", capacity, signal, {body, headers:{"X-Gildra-Tank-Seed":"31459"}});
try {
  const starts = [], release = new Map();
  let active = 0, peak = 0;
  globalThis.fetch = async (_, {body}) => {
    starts.push(body);
    peak = Math.max(peak, ++active);
    await new Promise(resolve => release.set(body, resolve));
    active--;
    return new Response(null, {status:201});
  };
  const cancel = new AbortController();
  const a = run("a"), b = run("b"), skipped = run("cancelled", 1, cancel.signal), c = run("c"), d = run("d");
  await tick();
  assert.deepEqual(starts, ["a", "b"]);
  release.get("a")();
  await a;
  assert.deepEqual(starts, ["a", "b"]);
  cancel.abort(new Error("cancelled"));
  await assert.rejects(skipped, error => error === cancel.signal.reason);
  assert.deepEqual(starts, ["a", "b", "c"]);
  release.get("c")();
  await c;
  assert.deepEqual(starts, ["a", "b", "c", "d"]);
  release.get("b")();
  release.get("d")();
  await Promise.all([b,d]);
  assert.equal(peak, 2);
  assert.equal(active, 0);
  console.log("PASS FIFO, capacity, cancelled head and permit reuse");

  let attempts = [];
  globalThis.fetch = async (_, init) => {
    attempts.push(init);
    if (init.body === "transport") throw new Error("transport");
    if (init.body === "build") return new Response(null, {status:503});
    if (init.body === "busy" && attempts.length === 2) return new Response(null, {status:201});
    return new Response(null, {status:503, headers:{"Retry-After":"1"}});
  };
  assert.equal((await run("busy",1)).status,201);
  assert.equal(attempts.length,2);
  assert.deepEqual(attempts[0],attempts[1]);
  attempts = [];
  await assert.rejects(run("saturated",1),/simulation_busy/);
  assert.equal(attempts.length,3);
  assert.deepEqual(attempts[0],attempts[1]);
  assert.deepEqual(attempts[1],attempts[2]);
  attempts = [];
  await assert.rejects(run("transport",1),/transport/);
  assert.equal((await run("build",1)).status,503);
  assert.equal(attempts.length,2);
  const stop = new AbortController();
  const pending = run("cancel",1,stop.signal);
  await tick();
  stop.abort();
  await assert.rejects(pending,{name:"AbortError"});
  assert.equal((await run("build",1)).status,503);
  assert.equal(attempts.length,4);
  console.log("PASS retry only explicit busy, exact payload, bounded wait, abort and transport failure");
} finally {
  globalThis.fetch = original;
}
