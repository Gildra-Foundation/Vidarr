import test from "node:test";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { join } from "node:path";
import { readFileSync } from "node:fs";
import { readMarket } from "../../../scripts/replay-auction-region.mjs";
import { counts } from "../../../scripts/replay-auction-necklaces.mjs";
import { trinketPlan } from "../../../scripts/replay-auction-trinkets.mjs";
import {
  guardedPurchases,
  referenceKeys,
  trinketTrial,
  trinketScores,
  selectDistinct,
} from "../../../scripts/replay-auction-trinket-combat.mjs";
import { compareTrinketDecisions } from "../../../scripts/replay-auction-trinket-finalists.mjs";

for (const snapshot of ["eu-20261225-0022", "us-20261225-0018"]) {
  test(snapshot + " covers physical auctions and checks distinct ordered trinket finalists", async () => {
    const eu = snapshot.startsWith("eu");
    const root = fileURLToPath(new URL("./fixtures/" + snapshot, import.meta.url)),
      dir = join(root, "trinkets"),
      region = readMarket(root);
    for (const spec of [72, 251]) {
      const plan = trinketPlan(region, dir, spec, root);
      const { lots, input, markets } = plan;
      assert.equal(new Set(lots.map((l) => [l.realm, l.auction].join(":"))).size, eu ? 604 : 1132);
      if (!eu) {
        assert.deepEqual(counts(lots), {
          admitted: 670,
          reference_mismatch: 253,
          variant_unverified: 2,
          driver_unverified: 129,
          equip_requirements_unverified: 55,
          socket_unverified: 23,
        });
        assert.deepEqual([input.variants.length, input.keys.length, plan.extra.length], [37, 437, 71]);
        assert.deepEqual(
          markets.map((m) => [m.realm, m.options, m.physical, m.conflicts, m.rows.length]),
          [
            [127, 18, 96, 0, 68],
            [3693, 3, 6, 0, 4],
            [1151, 6, 22, 0, 22],
            [11, 45, 1592, 274, 166],
            [3676, 111, 2880, 1232, 246],
          ],
        );
      }
      const deck = lots.filter((l) => l.item === 245855);
      assert.equal(deck.length, eu ? 60 : 27);
      const deckBonuses = new Set();
      assert.ok(deck.every((l) => l.reason === "reference_mismatch"));
      for (const market of markets) {
        const byId = new Map(region.realms.get(market.realm).offers.map((o) => [o.auctionId, o]));
        for (const l of deck.filter((l) => l.realm === market.realm)) {
          const o = byId.get(l.auction);
          assert.equal(o.contextId, 0);
          assert.deepEqual(o.modifiers, []);
          deckBonuses.add(o.bonusIds.join("/"));
        }
        const accepted = lots.filter(
          (l) =>
            l.realm === market.realm &&
            l.reason === "admitted" &&
            byId.get(l.auction).buyoutCopper <= market.gold * 10000,
        );
        assert.deepEqual(
          market.offers.map((o) => o.auctionId),
          accepted.map((l) => l.auction),
        );
      }
      assert.deepEqual([...deckBonuses].sort(), eu ? [""] : ["", "13669"]);
      const read = (name) => JSON.parse(readFileSync(join(dir, "trinkets-" + spec + "." + name + ".json")));
      const variants = new Map(input.variants.map((v) => [v.key, v]));
      const screen = trinketScores(dir, plan, "screen");
      if (!eu) assert.equal(read("screen").simulations + read("retained-screen").simulations, 286);
      const pieces = (k) => k.split("+").filter((key) => variants.get(key)?.setId === 1458).length;
      assert.deepEqual(
        [0, 1, 2].map((n) => input.keys.filter((k) => pieces(k) === n).length),
        eu ? [151, 86, 16] : [129, 260, 48],
      );
      const trace = read("trace");
      assert.equal(trace.sha256, input.sha256);
      assert.deepEqual(
        Object.keys(trace.scores).sort(),
        input.keys.filter((k) => k.split("+").includes("") || pieces(k) === 2),
      );
      for (const [key, row] of Object.entries(trace.scores)) {
        assert.equal(row.dps, screen.get(key).dps);
        assert.equal(row.distinctionPieces ?? 0, pieces(key));
        const ids = key.split("+").map((k) => variants.get(k)?.change.itemId);
        assert.ok(!row.buffs.some(([id]) => id === 365043));
        assert.equal(
          row.buffs.some(([id, , , uptime]) => id === 345230 && uptime > 0),
          ids.includes(245752),
        );
      }
      const { selected, checked } = selectDistinct(dir, plan);
      assert.equal(selected.keys.length, eu ? 18 : spec === 72 ? 44 : 43);
      assert.deepEqual(
        selected.results.map((s) => s.best.length),
        eu ? [5, 5, 5, 5] : [5, 5, 4, 4, 5, 5, 5, 5, 5, 5],
      );
      const trial = trinketTrial(dir, plan);
      const total = (field) => trial.ranking.results.reduce((n, r) => n + r[field], 0);
      assert.equal(total("thresholds"), eu ? 208 : 314);
      assert.equal(total("guarded"), total("thresholds"));
      assert.equal(total("direct"), eu ? (spec === 72 ? 199 : 204) : spec === 72 ? 277 : 259);
      for (const [k, v] of checked) assert.deepEqual(v, trial.full.get(k));
      const confirmed = trinketScores(dir, plan, "confirm", trial.ranking.keys);
      for (const [stage, keys] of [
        ["hybrid", guardedPurchases(dir, plan).keys],
        ["reference", referenceKeys(plan, trial.full)],
      ]) {
        for (const [k, v] of trinketScores(dir, plan, stage, keys)) assert.deepEqual(v, confirmed.get(k));
      }
      const decisions = await compareTrinketDecisions(region, plan, trial, confirmed);
      assert.equal(decisions.length, 2 * markets.length);
      for (const decision of decisions) {
        assert.ok(
          decision.hit &&
            decision.sameWinner &&
            decision.samePurchase &&
            decision.sameStatus &&
            decision.sameAlternatives,
          JSON.stringify(decision),
        );
        const { actual } = decision;
        if (decision.control === "MID2") {
          assert.equal(actual.price, 0);
          assert.deepEqual(actual.buy, []);
          assert.deepEqual(actual.reasons, []);
        } else if (decision.realm === 1925) {
          assert.equal(actual.buy.length, 2);
          assert.deepEqual(actual.reasons, ["trinket_order_unresolved"]);
        } else {
          assert.ok(actual.gain > 0 && actual.price > 0);
          assert.deepEqual(actual.buy, []);
          assert.deepEqual(actual.reasons, ["purchase_unresolved"]);
          assert.ok(actual.alternatives.length >= 2);
        }
      }
    }
  });
}
