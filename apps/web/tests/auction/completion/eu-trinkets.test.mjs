import test from "node:test";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { readMarket } from "../../../scripts/replay-auction-region.mjs";
import { counts } from "../../../scripts/replay-auction-necklaces.mjs";
import { trinketPlan, effectStatus } from "../../../scripts/replay-auction-trinkets.mjs";
import {
  shortlist,
  trinketScores,
  trinketTrial,
  finishTrinkets,
} from "../../../scripts/replay-auction-trinket-combat.mjs";
const root = fileURLToPath(new URL("./fixtures/eu-20261225-0022", import.meta.url));
const dir = join(root, "trinkets"),
  region = readMarket(root);
const plans = [72, 251].map((spec) => trinketPlan(region, dir, spec, root));
test("every physical EU trinket has a disposition and ordered pairs use exact legal receipts", () => {
  for (const { lots, input, extra, markets } of plans) {
    assert.deepEqual(counts(lots), {
      admitted: 145,
      driver_unverified: 45,
      equip_requirements_unverified: 59,
      set_or_socket_unverified: 236,
      reference_mismatch: 118,
      variant_unverified: 1,
    });
    assert.deepEqual([input.variants.length, input.keys.length, extra.length], [17, 151, 19]);
    assert.deepEqual(
      markets.map((m) => [m.realm, m.options, m.physical, m.conflicts, m.rows.length]),
      [
        [1925, 18, 286, 30, 98],
        [1403, 59, 1142, 328, 62],
      ],
    );
    for (const key of input.keys) assert.ok(input.keys.includes(key.split("+").reverse().join("+")));
  }
});
test("native registration must match the pinned host and the complete effect multiset", () => {
  const v = { itemId: 245829, itemLevel: 220 };
  const proof = {
    itemId: 245829,
    level: 220,
    expected: [["equip", 1245050]],
    found: [["equip", 1245050]],
    empty: false,
  };
  assert.equal(effectStatus(proof, v), "admitted");
  for (const change of [
    { found: [] },
    { level: 24 },
    { itemId: 245750 },
    { found: [...proof.found, ...proof.found] },
    { found: [["use", 1245050]] },
    { empty: true },
    { expected: [], found: [] },
  ]) {
    assert.notEqual(effectStatus({ ...proof, ...change }, v), "admitted");
  }
});
test("native combat confirms lost set action, slot-sensitive activations and passive damage", () => {
  for (const plan of plans) {
    const { input } = plan,
      spec = input.spec;
    const screen = trinketScores(dir, plan, "screen");
    const report = JSON.parse(readFileSync(join(dir, "trinkets-" + spec + ".trace.json")));
    assert.equal(report.sha256, input.sha256);
    assert.equal(report.spec, spec);
    assert.equal(report.profile, input.profile);
    assert.equal(report.itemNames, "dbc");
    assert.equal(report.revision, "18428cd");
    assert.deepEqual(
      Object.keys(report.scores).sort(),
      input.keys.filter((k) => k.split("+").includes("")),
    );
    for (const [key, r] of Object.entries(report.scores)) {
      assert.deepEqual([r.seed, r.n, r.dps, r.se], [34001, 100, screen.get(key).dps, screen.get(key).dpsError]);
      const [left, right] = key.split("+");
      assert.equal(
        r.actions.some(([host, spell, , , dps]) => host === 270173 && spell === 1306624 && dps > 0),
        !right,
      );
      if (key === "+") continue;
      const v = input.variants.find((x) => x.key === (left || right));
      const id = v.change.itemId;
      if (id === 245846)
        assert.ok(r.actions.some(([host, spell, , , dps]) => host === id && spell === 1247411 && dps > 0));
      if (id === 245750) assert.ok(r.buffs.some(([spell, , , uptime]) => spell === 1244617 && uptime > 0));
      if (id === 245829)
        assert.ok(r.buffs.some(([spell, , , uptime]) => [1252487, 1252488].includes(spell) && uptime > 0));
      if ([32658, 55881].includes(id)) {
        const spell = id === 32658 ? 40729 : 92199;
        assert.equal(
          r.buffs.some(([s, , , uptime]) => s === spell && uptime > 0),
          spec === 251 || !!left,
        );
      }
    }
    const { guard } = shortlist(plan, screen);
    assert.equal(guard.length, spec === 72 ? 13 : 17);
  }
});
import { guardedPurchases, referenceKeys } from "../../../scripts/replay-auction-trinket-combat.mjs";
test("the guarded path selects five before loading exhaustive scores and confirms the same purchases", () => {
  for (const plan of plans) {
    const fury = plan.input.spec === 72;
    const { checked, keys, finalists } = guardedPurchases(dir, plan);
    const verified = trinketScores(dir, plan, "hybrid", keys);
    assert.equal(verified.size, fury ? 13 : 15);
    const trial = trinketTrial(dir, plan);
    const confirmed = trinketScores(dir, plan, "confirm", trial.ranking.keys);
    const exactKeys = referenceKeys(plan, trial.full);
    assert.deepEqual(
      exactKeys,
      [...new Set(trial.ranking.results.flatMap((r) => [r.control, ...r.all.map((x) => x.key)]))].sort(),
    );
    const reference = trinketScores(dir, plan, "reference", exactKeys);
    for (const [key, value] of reference) assert.deepEqual(value, confirmed.get(key));
    for (const [key, v] of verified) assert.deepEqual(v, confirmed.get(key));
    for (const [key, v] of checked) assert.deepEqual(v, trial.full.get(key));
    const results = finishTrinkets(trial, confirmed);
    assert.deepEqual(
      results.map((r) => [r.rows, r.direct, r.guarded, r.thresholds]),
      [
        [98, 35, 35, 35],
        [82, fury ? 31 : 35, 35, 35],
        [62, 31, 31, 31],
        [62, 31, 31, 31],
      ],
    );
    for (const [i, r] of results.entries()) {
      const { best, control } = finalists[i];
      assert.equal(best.length, 5);
      assert.deepEqual(
        best.map((b) => b.key),
        trial.ranking.results[i].group.map((b) => b.key),
      );
      assert.ok(r.guardedMatch && r.directMatch);
      if (control === "+") {
        assert.equal(r.reference.price, 0);
        assert.ok(r.reference.clear);
      } else {
        assert.equal(r.reference.price, r.realm === 1925 ? 12305800 : 8337800);
        assert.equal(r.reference.gain.toFixed(2), fury ? "5.42" : "6.48");
        assert.equal(r.reference.clear, false);
      }
    }
    let unequal = 0;
    for (const [key, s] of trial.full) {
      const reverse = key.split("+").reverse().join("+");
      if (
        plan.input.keys.includes(key) &&
        key < reverse &&
        key.split("+").every(Boolean) &&
        trial.full.get(reverse).dps !== s.dps
      )
        unequal++;
    }
    assert.equal(unequal, 12);
  }
});
import { verifyMarketCandidates } from "../../../lib/wow/auctionGearMarketFinal.ts";
import { auctionGearPurchase } from "../../../lib/wow/auctionGearPlanner.ts";
import { receiptChecker } from "../../../scripts/replay-auction-receipt.mjs";
import { confirmedTrinketSwap } from "../../../lib/wow/auctionTrinketPurchase.ts";

test("the verified market can settle the shopping list while leaving slot order open", async () => {
  const engine = "SimulationCraft 1210-01 · 18428cd",
    slots = ["TRINKET_1", "TRINKET_2"];
  for (const plan of plans) {
    const { checked, keys, finalists } = guardedPurchases(dir, plan);
    const verified = trinketScores(dir, plan, "hybrid", keys);
    for (const { realm, control, best } of finalists) {
      const offers = plan.markets.find((m) => m.realm === realm).offers;
      const check = receiptChecker(region.realms.get(realm).offers, region.prices);
      const options = offers.flatMap((o) =>
        slots.map((slotType) => ({
          ...o,
          id: [o.auctionId, slotType, o.variantKey].join(":"),
          candidate: { ...o.candidate, slotType },
        })),
      );
      const byId = new Map(options.map((o) => [o.id, o]));
      const recommendations = best.map((row) => {
        let i = 0;
        const picks = row.keys.flatMap((k, j) =>
          k ? [byId.get([row.auctions[i++], slots[j], k].join(":"))] : [],
        );
        return {
          optionIds: picks.map((o) => o.id),
          purchases: picks.map(auctionGearPurchase),
          simulation: { engine, ...row.scores[0] },
          configuration: {
            ...row.configuration,
            consumables: [],
            slots: picks.map((o) => ({
              slotType: o.candidate.slotType,
              variantKey: o.variantKey,
              enchantId: 0,
              gemIds: [],
            })),
          },
        };
      });
      const now = new Date().toISOString(),
        profile = plan.input.profile,
        budgetCopper = 12500000;
      const context = {
        profileFingerprint: profile,
        market: { id: realm, sourceUpdatedAt: now },
        specId: plan.input.spec,
        currentBySlot: new Map(),
        character: { region: "eu", level: 90 },
        input: { budgetCopper, objective: "dps" },
        async simulate(picks, signal, owned, mode) {
          const key = slots
            .map(
              (slot, i) => picks.find((o) => o.candidate.slotType === slot)?.variantKey ?? control.split("+")[i],
            )
            .join("+");
          const score = (mode === "confirm" ? verified : checked).get(key);
          assert.ok(score, key);
          return { ...score, engine, confidence: 95, iterations: mode === "confirm" ? 2000 : 750 };
        },
      };
      const screened = {
        candidates: { market: realm, profile, validUntil: 0, stage: { recommendations, reasons: [] } },
        reasons: new Set(),
      };
      const decision = await verifyMarketCandidates(
        context,
        options,
        screened,
        new AbortController().signal,
        async () => ({ prices: {}, fetchedAt: now, sourceUpdatedAt: now }),
      );
      if (control === "+") {
        assert.equal(decision.recommendations.length, 0);
        continue;
      }
      assert.deepEqual(decision.reasons, ["trinket_order_unresolved"]);
      assert.equal(decision.recommendations.length, 1);
      const [winner] = decision.recommendations;
      assert.equal(winner.simulation.iterations, 2000);
      assert.deepEqual(
        winner.purchases.map((p) => p.itemId),
        [245829, 245750],
      );
      const { itemsCopper, totalCopper } = winner.configuration;
      assert.ok(
        check({
          budgetCopper,
          result: { itemsCopper, totalCopper, purchases: winner.purchases, enhancement: winner },
        }).exact,
      );
      const reverse = structuredClone(winner);
      for (const p of [...reverse.purchases, ...reverse.configuration.slots])
        p.slotType = slots[1 - slots.indexOf(p.slotType)];
      const base = { ...winner.simulation, ...verified.get(control) };
      const pair = [winner, reverse];
      assert.equal(confirmedTrinketSwap(pair, pair, base), true);
      for (const change of [
        (r) => r.purchases[0].auctionId++,
        (r) => r.purchases[0].quantity++,
        (r) => r.configuration.consumables.push({}),
        (r) => (r.simulation.iterations = 750),
        (r) => (r.simulation.simcModelWarningV1 = true),
        (r) => (r.configuration.slots[0].enchantId = 1),
        (r) => (r.simulation.dps = base.dps),
      ]) {
        const changed = structuredClone(pair);
        change(changed[1]);
        assert.equal(confirmedTrinketSwap(changed, changed, base), false);
      }
      assert.equal(confirmedTrinketSwap(pair, [...pair, structuredClone(winner)], base), false);
    }
  }
});
