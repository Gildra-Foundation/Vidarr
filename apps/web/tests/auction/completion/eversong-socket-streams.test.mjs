import { test } from "node:test";
import assert from "node:assert/strict";
import { socketDomain } from "../../../scripts/replay-auction-socket-pairs.mjs";
import {
  compareStreams,
  readStream,
  streamInputs,
  recheckMiss,
} from "../../../scripts/replay-auction-socket-streams.mjs";

const domain = socketDomain("equipped");
const streams = streamInputs(domain);

test("Eversong socket streams keep the full-budget winner but disagree at lower budgets", () => {
  for (const [a, b, count] of [
    ["original", "confirm", 28],
    ["original", "second", 36],
    ["first", "second", 55],
    ["confirm", "second", 65],
    ["second", "confirm", 63],
  ]) {
    const check = compareStreams(domain, streams[a], streams[b]);
    assert.equal(check.prices, 66);
    assert.equal(check.hit, count);
    assert.equal(check.leader, 240983);
    assert.equal(check.winner, 240983);
  }
  const { losses, reserve } = compareStreams(domain, streams.original, streams.second);
  assert.equal(losses.length, 1);
  assert.equal(losses[0].position, 7);
  const result = recheckMiss(domain, streams);
  assert.equal(result.budget, 2443800);
  assert.equal(result.best, 240971);
  assert.equal(result.leader, 240891);
  assert.ok(result.delta > 317 && result.significant);
  assert.equal(reserve.six, 36);
  assert.equal(reserve.special, 66);
  assert.ok(reserve.recovered.includes(result.budget));
});

test("wrong stream, precision and incomplete samples cannot enter the comparison", () => {
  const raw = JSON.stringify({ seed: 1729012402, sources: domain.sources, scores: {} });
  assert.throws(() => readStream(domain, 1729012401, 750, raw), assert.AssertionError);
  assert.throws(() => readStream(domain, 1729012402, 2000, raw), assert.AssertionError);
  assert.throws(() => readStream(domain, 1729012401, 2000), assert.AssertionError);
});
