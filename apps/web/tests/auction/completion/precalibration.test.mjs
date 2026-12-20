import test from "node:test";
import assert from "node:assert/strict";
import { idleCalibrator, prepareAuctionWeights, warmNativeBaseline } from "../../../lib/wow/auctionGearWarmup.ts";

test("one lease per profile, separate consumers and no cross-owner cancellation", async () => {
  const idle = idleCalibrator(), a = new AbortController(), b = new AbortController();
  let calls = 0, pending;
  const work = signal => {
    calls++;
    pending = signal;
    return new Promise(resolve => signal.addEventListener("abort", () => resolve(false)));
  };
  const first = idle.prepare("alice", "one", "profile-1", a.signal, work);
  const second = idle.prepare("alice", "two", "profile-1", b.signal, work);
  assert.equal(await idle.prepare("bob", "one", "profile-1", b.signal, work), false);
  assert.equal(await idle.prepare("alice", "other", "profile-2", b.signal, work), false);
  idle.cancel("bob", "one");
  b.abort();
  assert.equal(pending.aborted, false);
  a.abort();
  assert.equal(pending.aborted, true);
  assert.deepEqual(await Promise.all([first,second]), [false,false]);
  assert.equal(await idle.prepare("alice", "three", "profile-1", new AbortController().signal, work), false);
  assert.equal(calls, 1);
});

test("reject injected armory data and avoid reading profiles during active work", async () => {
  const user = { id:"owner", token:"unused" }, input = { characterSlug:"hero", locale:"ru", precalibrate:"1".repeat(32) };
  const signal = new AbortController().signal;
  for (const extra of [{armory:{}}, {gearChanges:[]}, {targets:30}, {precalibrate:""}, {action:"search"}]) {
    await assert.rejects(prepareAuctionWeights(user, {...input,...extra}, signal, () => false), /invalid_plan_request/);
  }
  assert.equal(await prepareAuctionWeights(user,input,signal,() => true),false);
});

test("private native request contains the actor and encounter without prices, client gear or credentials", async t => {
  const encounter = {fightLengthSeconds:120, targets:1, scenario:"single-target"};
  const armory = {profile:{level:90},specializations:{},equipment:{equipped_items:[]}};
  const owner = "a".repeat(64);
  const send = t.mock.method(globalThis,"fetch", async (url,options) => {
    assert.equal(url,"http://worker/v1/wow/rotation/simulations");
    assert.equal(options.headers["X-Gildra-Auction-Owner"], owner);
    assert.equal(options.headers["X-Gildra-Auction-Prepare"], "1");
    assert.deepEqual(JSON.parse(options.body), {spec:"fury-warrior",...encounter,actionListMode:"native",
      talentLoadout:"talents",armory,precision:"auction-candidate"});
    return new Response(null,{status:204,headers:{"X-Gildra-Auction-Ready":"1"}});
  });
  assert.equal(await warmNativeBaseline("http://worker",owner,"fury-warrior",encounter,
    {...armory,activeTalentLoadout:"talents",token:"never",prices:[2]},new AbortController().signal),true);
  assert.equal(send.mock.calls.length,1);
});
