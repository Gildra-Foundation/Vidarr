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
import { guardedPurchases } from "../../../scripts/replay-auction-trinket-combat.mjs";
test("the guarded path selects five before loading exhaustive scores and confirms the same purchases", () => {
  for (const plan of plans) {
    const fury = plan.input.spec === 72;
    const { checked, keys, finalists } = guardedPurchases(dir, plan);
    const verified = trinketScores(dir, plan, "hybrid", keys);
    assert.equal(verified.size, fury ? 13 : 15);
    const trial = trinketTrial(dir, plan);
    const confirmed = trinketScores(dir, plan, "confirm", trial.ranking.keys);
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
