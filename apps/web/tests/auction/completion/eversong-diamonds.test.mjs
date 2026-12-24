import { test } from "node:test";
import assert from "node:assert/strict";
import { checkProfiles, replayDiamonds } from "../../../scripts/replay-auction-diamonds.mjs";

test("hybrid stats agree with six native profiles and the priced gem catalog", () => {
  const profiles = checkProfiles();
  for (const tier of ["MID1", "MID2"]) {
    for (const spec of ["Warrior_Fury", "Death_Knight_Frost", "Mage_Fire"]) {
      const { scores, stats, warnings } = profiles[tier + "_" + spec];
      assert.ok(warnings.length);
      for (const n of [750, 2000]) {
        assert.ok(scores[n][240967][0] > scores[n][240969][0]);
        if (spec === "Warrior_Fury") {
          assert.equal(stats[240971][37], 13);
          assert.ok(scores[n][240971][0] > scores[n][240969][0]);
        } else {
          assert.deepEqual(stats[240971], stats[240969]);
          assert.deepEqual(scores[n][240971], scores[n][240969]);
        }
      }
    }
  }
});

test(
  "Rust projects four unseen diamonds per profile and verifies purchases including the empty socket",
  { skip: !process.env.GILDRA_TEST_SOCKET_RESPONSE },
  () => {
    const { results, markets } = replayDiamonds();
    for (const row of results) {
      assert.equal(row.first, 11);
      assert.equal(row.hits, 11);
      assert.equal(row.winner, row.original);
      assert.equal(row.empty.prices, 11);
      assert.equal(row.empty.hit, 11);
      assert.equal(row.empty.first, 11);
      assert.ok(row.empty.winners.length >= 3);
      assert.ok(row.maxError < 0.5 && row.mae < 0.2);
    }
    assert.deepEqual(
      markets.map((row) => row.hit),
      [56, 59, 60, 60],
    );
    for (const row of markets) assert.ok(row.maxError < 0.5 && row.mae < 0.2 && row.significantLosses === 0);
  },
);
