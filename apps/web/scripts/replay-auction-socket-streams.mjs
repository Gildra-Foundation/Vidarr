import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { socketDomain } from "./replay-auction-socket-pairs.mjs";
import { midnightGemRating90 } from "../lib/wow/auctionMidnightGemRatings.ts";
import { nativeGearSimulationMeasurement, compareGearSimulationResults } from "../lib/wow/gearSimulation.ts";

const fixture = new URL("../tests/auction/completion/fixtures/eversong/", import.meta.url);
const rating = (id) => midnightGemRating90(id)?.ratings;
export function readStream(
  domain,
  seed,
  iterations,
  raw = readFileSync(new URL(seed ? "sockets.stream" + seed + ".json" : "sockets.confirm.json", fixture)),
) {
  const data = JSON.parse(raw);
  assert.deepEqual(data.sources, domain.sources);
  assert.equal(data.seed, seed);
  const ids =
    seed === 1729012403
      ? [240971, 240891, 240893, 240860, 240899, 240862]
      : [0, ...Object.keys(domain.quotes.prices).map(Number)];
  assert.equal(Object.keys(data.scores).length, ids.length);
  return new Map(
    ids.map((id) => {
      const value = nativeGearSimulationMeasurement(data.scores[id]);
      assert.equal(value.iterations, iterations);
      assert.equal(value.engine, domain.baseline.engine);
      assert.ok(!value.simcModelWarningV1 && value.dpsError > 0);
      return [id, value];
    }),
  );
}

export function streamInputs(domain) {
  const ids = Object.keys(domain.quotes.prices).map(Number);
  const original = new Map([[0, domain.baseline], ...ids.map((id) => [id, domain.gems.get("owned:/" + id)])]);
  const first = readStream(domain, 1729012401, 750);
  const second = readStream(domain, 1729012402, 2000);
  const confirm = readStream(domain, undefined, 2000);
  for (const id of [0, ...ids]) {
    assert.notEqual(original.get(id).dps, first.get(id).dps);
    assert.notEqual(confirm.get(id).dps, second.get(id).dps);
  }
  return { original, first, confirm, second };
}

// Include each distinct commodity price once. Always keep the option
// to skip the purchase when measuring the cost of a missed winner.
export function compareStreams(domain, candidates, reference) {
  const ids = Object.keys(domain.quotes.prices).map(Number);
  const cost = (id) => domain.quotes.prices[id].ladder[0][0];
  const rank = (scores) =>
    ids.slice().sort((a, b) => scores.get(b).dps - scores.get(a).dps || cost(a) - cost(b) || a - b);
  const screen = rank(candidates),
    actual = rank(reference);
  const budgets = new Set(ids.map(cost));
  const losses = [];
  // Compare a sixth raw score with a separate non-rating gem check.
  // Never count either recovery as a strict top-five hit.
  const reserve = { six: 0, special: 0, extra: 0, recovered: [] };
  let worstRank = 0;
  let first = 0,
    hit = 0,
    significantLosses = 0,
    worstLoss = 0;
  for (const budget of budgets) {
    const best = actual.find((id) => cost(id) <= budget);
    const eligible = screen.filter((id) => cost(id) <= budget);
    const position = eligible.indexOf(best) + 1;
    worstRank = Math.max(worstRank, position);
    const choices = eligible.slice(0, 5);
    const special = eligible.find((id) => !rating(id));
    if (eligible.slice(0, 6).includes(best)) reserve.six++;
    if (special && !choices.includes(special)) reserve.extra++;
    if (choices.includes(best) || special === best) reserve.special++;
    if (special === best && !choices.includes(best)) reserve.recovered.push(budget);
    if (choices[0] === best) first++;
    if (choices.includes(best)) hit++;
    const verified = [0, ...choices].map((id) => reference.get(id)).sort((a, b) => b.dps - a.dps)[0];
    const gap = compareGearSimulationResults(verified, reference.get(best));
    if (gap.deltaDps > 0 && gap.uncertainty.significant) {
      significantLosses++;
      losses.push({ budget, best, position, choices, deltaDps: gap.deltaDps });
    }
    worstLoss = Math.max(worstLoss, (100 * gap.deltaDps) / reference.get(0).dps);
  }
  const gain = (scores, id) => scores.get(id).dps / scores.get(0).dps;
  const mae =
    (100 * ids.reduce((sum, id) => sum + Math.abs(gain(candidates, id) - gain(reference, id)), 0)) / ids.length;
  const maxError =
    100 * Math.max(...ids.map((id) => Math.abs(candidates.get(id).dps / reference.get(id).dps - 1)));
  return {
    prices: budgets.size,
    first,
    hit,
    significantLosses,
    losses,
    worstRank,
    reserve,
    worstLoss,
    mae,
    maxError,
    leader: screen[0],
    winner: actual[0],
    full: screen.slice(0, 5).includes(actual[0]),
  };
}

export function recheckMiss(domain, streams) {
  const { losses } = compareStreams(domain, streams.original, streams.second);
  assert.equal(losses.length, 1);
  const [{ best, choices, budget }] = losses;
  const scores = readStream(domain, 1729012403, 10000);
  assert.deepEqual([...scores.keys()], [best, ...choices]);
  for (const id of scores.keys()) assert.ok(domain.quotes.prices[id].ladder[0][0] <= budget);
  const [leader] = choices.slice().sort((a, b) => scores.get(b).dps - scores.get(a).dps);
  const gap = compareGearSimulationResults(scores.get(leader), scores.get(best));
  return { budget, best, leader, delta: gap.deltaDps, significant: gap.uncertainty.significant };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const domain = socketDomain("equipped");
  const streams = streamInputs(domain);
  for (const [a, b] of [
    ["original", "first"],
    ["original", "confirm"],
    ["original", "second"],
    ["first", "confirm"],
    ["first", "second"],
    ["confirm", "second"],
    ["second", "confirm"],
  ]) {
    console.log(a, b, JSON.stringify(compareStreams(domain, streams[a], streams[b])));
  }
  console.log("followup", JSON.stringify(recheckMiss(domain, streams)));
}
