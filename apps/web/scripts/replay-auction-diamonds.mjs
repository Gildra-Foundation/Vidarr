import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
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
