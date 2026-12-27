import { test } from "node:test";
import assert from "node:assert/strict";
import { checkProfiles } from "../../../scripts/replay-auction-diamonds.mjs";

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
