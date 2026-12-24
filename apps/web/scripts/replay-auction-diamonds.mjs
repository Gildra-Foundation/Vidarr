import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";
import { prepareEversong } from "./replay-auction-eversong.mjs";
import { socketDomain } from "./replay-auction-socket-pairs.mjs";
import { projectRatings, streamInputs, compareStreams } from "./replay-auction-socket-streams.mjs";
import { midnightGemRating90 } from "../lib/wow/auctionMidnightGemRatings.ts";

const rust = new URL("../../../standalone/retail-formulas/", import.meta.url);
const fixture = new URL("../tests/auction/completion/fixtures/eversong/diamond-profiles.json", import.meta.url);
const table = new Map(
  readFileSync(new URL("data/sockets.jsonl", rust), "utf8")
    .trim()
    .split("\n")
    .map((line) => {
      const row = JSON.parse(line);
      return [row.id, row];
    }),
);
const specials = [...table.values()].filter((row) => row.primary > 0).map((row) => row.id);

export function checkProfiles() {
  const { profiles, seeds } = JSON.parse(readFileSync(fixture));
  assert.deepEqual(seeds, { 750: 1729012501, 2000: 1729012502 });
  assert.equal(Object.keys(profiles).length, 6);
  assert.equal(table.size, 75);
  assert.equal(specials.length, 11);
  for (const [id, gem] of table)
    if (!gem.primary)
      assert.deepEqual(midnightGemRating90(id), { descriptionId: gem.description, ratings: gem.ratings });
  for (const [name, profile] of Object.entries(profiles)) {
    const { stats, scores, companions, original } = profile;
    assert.match(profile.sha256, /^[a-f0-9]{64}$/);
    assert.ok(specials.includes(original));
    assert.ok(companions.every((id) => midnightGemRating90(id)));
    for (const id of [0, ...specials]) {
      const expected = { ...stats[0] };
      if (id) {
        const gem = table.get(id);
        expected[name.endsWith("Fire") ? 3 : 0] += gem.primary;
        if (name.endsWith("Fury") && gem.armor) expected[37] = gem.armor;
      }
      assert.deepEqual(stats[id], expected);
      for (const n of [750, 2000]) {
        const [score, error] = scores[n][id];
        assert.ok(Number.isFinite(score) && score > 0 && Number.isFinite(error) && error > 0);
      }
    }
  }
  return profiles;
}

function estimate(spec, talents, companions, source) {
  const args = [spec, talents, companions.join("/") || "0", source.get(0).dps, source.get(240983).dps];
  if (companions.length) args.push(source.get(240967).dps);
  const result = execFileSync(fileURLToPath(new URL("target/release/examples/diamond_response", rust)), [], {
    input: args.join(" ") + "\n",
    encoding: "utf8",
  });
  const predictions = new Map(
    result
      .trim()
      .split("\n")
      .map((line) => line.split(" ").map(Number)),
  );
  assert.deepEqual(
    [...predictions.keys()],
    companions.length ? [240966, 240970, 240971, 240982] : [240966, 240967, 240970, 240971, 240982],
  );
  return predictions;
}

export function projectOwnedSockets(domain, source) {
  const { input } = prepareEversong("neck100-v3");
  assert.equal(input.equipment.equipped_items.flatMap((i) => i.sockets ?? []).filter((s) => s.item).length, 0);
  assert.equal(domain.sources[0], input.sha256);
  const { mixed } = projectRatings(domain, source, {});
  const special = estimate(72, input.talents, [], source);
  for (const [id, dps] of special) mixed.set(id, { dps });
  return mixed;
}

export function replayDiamonds() {
  const domain = socketDomain("equipped");
  const profiles = checkProfiles();
  const price = (id) => domain.quotes.prices[id].ladder[0][0];
  const results = [];
  for (const [name, { talents, companions, original, scores }] of Object.entries(profiles)) {
    const spec = name.endsWith("Fire") ? 63 : name.endsWith("Fury") ? 72 : 251;
    const source = new Map([0, ...specials].map((id) => [id, { dps: scores[750][id][0] }]));
    const predicted = estimate(spec, talents, companions, source);
    const cost = (id) => (id === original ? 0 : price(id));
    const actual = (id) => scores[2000][id][0];
    const forecast = (id) => predicted.get(id) ?? source.get(id).dps;
    const order = (get) => (a, b) => get(b) - get(a) || cost(a) - cost(b) || a - b;
    const errors = [...predicted].map(([id, value]) => ({
      dps: 100 * Math.abs(value / actual(id) - 1),
      gain: 100 * Math.abs(value / source.get(original).dps - actual(id) / actual(original)),
    }));
    const budgets = new Set(specials.map(cost));
    let hits = 0,
      first = 0;
    for (const budget of budgets) {
      const eligible = specials.filter((id) => cost(id) <= budget);
      const winner = eligible.slice().sort(order(actual))[0];
      const top = eligible
        .filter((id) => id !== original)
        .sort(order(forecast))
        .slice(0, 5);
      if (winner === original || top.includes(winner)) hits++;
      if (eligible.sort(order(forecast))[0] === winner) first++;
    }
    // Without the starting gem the best purchase can change with price.
    // The full reference set is also used to verify every predicted top five.
    const empty = { prices: 0, first: 0, hit: 0, loss: 0, winners: [] };
    const byScore = (get) => (a, b) => get(b) - get(a) || price(a) - price(b) || a - b;
    for (const budget of [...new Set(specials.map(price))].sort((a, b) => a - b)) {
      const eligible = specials.filter((id) => price(id) <= budget);
      const winner = eligible.slice().sort(byScore(actual))[0];
      const top = eligible.sort(byScore(forecast)).slice(0, 5);
      empty.prices++;
      if (top[0] === winner) empty.first++;
      if (top.includes(winner)) empty.hit++;
      const verified = top.sort(byScore(actual))[0];
      empty.loss = Math.max(empty.loss, (100 * (actual(winner) - actual(verified))) / actual(0));
      if (empty.winners.at(-1) !== winner) empty.winners.push(winner);
    }
    results.push({
      empty,
      name,
      original,
      colors: new Set(companions.map((id) => table.get(id).description)).size,
      budgets: budgets.size,
      hits,
      first,
      winner: specials.slice().sort(order(actual))[0],
      mae: errors.reduce((s, e) => s + e.gain, 0) / errors.length,
      maxError: Math.max(...errors.map((e) => e.dps)),
      armorDps: actual(240971) - actual(240969),
    });
  }
  const streams = streamInputs(domain);
  const markets = [];
  for (const source of ["original", "first"]) {
    const mixed = projectOwnedSockets(domain, streams[source]);
    for (const target of ["confirm", "second"]) {
      const { hit, first, worstLoss, mae, maxError, significantLosses } = compareStreams(
        domain,
        mixed,
        streams[target],
      );
      markets.push({ source, target, hit, first, worstLoss, mae, maxError, significantLosses });
    }
  }
  return { results, markets };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href)
  console.log(JSON.stringify(replayDiamonds()));
