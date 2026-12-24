import assert from "node:assert/strict";
import { prepareEversong } from "./replay-auction-eversong.mjs";
import { receiptChecker } from "./replay-auction-receipt.mjs";
import { assembleAuctionGear } from "../lib/wow/auctionGearPlanner.ts";
import { nativeGearSimulationMeasurement } from "../lib/wow/gearSimulation.ts";

const key = (selected) =>
  selected
    .slice()
    .sort((a, b) => a.candidate.slotType.localeCompare(b.candidate.slotType))
    .map((o) => o.variantKey)
    .join("+");
const cost = (selected) => selected.reduce((sum, o) => sum + o.costCopper, 0);

export function pairDomain(candidate, finalist, single) {
  const axes = ["neck100-v3", "shoulder500"].map(prepareEversong);
  const [neck, shoulder] = axes;
  for (const field of ["equipment", "specializations", "talents", "spec"])
    assert.deepEqual(neck.input[field], shoulder.input[field]);
  for (const field of ["loadout", "encounter", "specId"])
    assert.deepEqual(neck.snapshot[field], shoulder.snapshot[field]);
  const { offers: left, ...metadata } = neck.snapshot.market;
  const { offers: right, ...other } = shoulder.snapshot.market;
  assert.deepEqual(metadata, other);
  const market = { ...metadata, offers: [...left, ...right] };
  assert.equal(new Set(market.offers.map((o) => o.auctionId)).size, market.offers.length);
  const options = axes.flatMap((axis) => axis.snapshot.options);
  const selectedSlots = axes.flatMap((axis) => axis.snapshot.selectedSlots);
  const choices = [];
  // Independent Cartesian enumeration, including keep/skip on either axis.
  for (const a of [null, ...neck.snapshot.options])
    for (const b of [null, ...shoulder.snapshot.options]) {
      const items = [a, b].filter(Boolean);
      choices.push({ items, key: key(items), cost: cost(items) });
    }
  const keys = new Set(choices.map((c) => c.key));
  const scores = {};
  for (const [stage, batch, n] of [
    ["candidate", candidate, 100],
    ["finalist", finalist, 750],
  ]) {
    assert.deepEqual(
      batch.sources,
      axes.map((a) => a.input.sha256),
    );
    assert.deepEqual(new Set(Object.keys(batch.scores)), keys);
    const measured = (score) => {
      assert.equal(score.iterations, n);
      assert.equal(score.engine, "SimulationCraft 1210-01 · 18428cd");
      return nativeGearSimulationMeasurement(score);
    };
    const empty = new Map(Object.entries(batch.scores).map(([id, score]) => [id, measured(score)]));
    // The two-slot replacement leaves exactly the same character in both runs.
    // A single replacement must retain the other item in the equipped run.
    const equipped = new Map(empty);
    for (const [i, axis] of axes.entries()) {
      const full = single[i];
      assert.equal(full.sha256, axis.input.sha256);
      const base = measured(full.baseline["auction-" + stage]);
      if (i) assert.deepEqual(equipped.get(""), base);
      equipped.set("", base);
      for (const o of axis.snapshot.options)
        equipped.set(o.variantKey, measured(full.scores[o.variantKey][stage]));
    }
    scores[stage] = { empty, equipped };
  }
  return {
    market,
    options,
    selectedSlots,
    choices,
    scores,
    loadout: neck.snapshot.loadout,
    specId: neck.snapshot.specId,
  };
}

export async function replayPair(domain, budgetCopper, mode, pageSize = 2000) {
  const { market, options, selectedSlots, choices, scores, loadout, specId } = domain;
  const lookup = (stage, selection) => {
    const score = scores[stage][mode].get(key(selection));
    assert.ok(score);
    return score;
  };
  const affordable = choices.filter((c) => c.cost <= budgetCopper);
  const rank = (stage) => (a, b) =>
    lookup(stage, b.items).dps - lookup(stage, a.items).dps || a.cost - b.cost || a.key.localeCompare(b.key);
  const [best] = affordable.sort(rank("finalist"));
  const screen = [...new Set(affordable.sort(rank("candidate")).map((c) => c.key))].slice(0, 5);
  const checked = new Set();
  const now = Date.now;
  let result,
    checkpoint,
    turns = 0;
  try {
    Date.now = () => Date.parse(market.fetchedAt);
    do {
      assert.ok(++turns < 500);
      ({ result, checkpoint } = await assembleAuctionGear({
        searchId: "pair-" + mode,
        objective: "dps",
        market,
        options: options.filter((o) => o.costCopper <= budgetCopper),
        specId,
        selectedSlots,
        budgetCopper,
        loadout: mode === "empty" ? loadout.filter((o) => !selectedSlots.includes(o.slotType)) : loadout,
        signal: new AbortController().signal,
        maxNewSimulations: pageSize,
        checkpoint,
        simulate: async (selected) => lookup("candidate", selected),
        recheckEquipment: async (selected) => {
          checked.add(key(selected));
          return lookup("finalist", selected);
        },
        preciseSingleCards: true,
      }));
      if (!result.exhaustiveComplete) checkpoint = JSON.parse(JSON.stringify(checkpoint));
    } while (!result.exhaustiveComplete);
  } finally {
    Date.now = now;
  }
  assert.ok(result.exhaustiveComplete);
  assert.equal(result.comparison.baselineDps, lookup("finalist", []).dps);
  assert.equal(result.comparison.candidateDps, lookup("finalist", best.items).dps);
  assert.equal(result.spentCopper, best.cost);
  assert.deepEqual(result.purchases.map((p) => p.variantKey).sort(), best.items.map((o) => o.variantKey).sort());
  const receipt = {
    budgetCopper,
    result: { purchases: result.purchases, itemsCopper: result.spentCopper, totalCopper: result.spentCopper },
  };
  assert.ok(receiptChecker(market.offers, {})(receipt).exact);
  return {
    budgetCopper,
    mode,
    affordable: affordable.length,
    distinct: new Set(affordable.map((c) => c.key)).size,
    checked: checked.size,
    confirmed: result.bestDpsConfirmed?.spentCopper ?? null,
    turns,
    topChecked: screen.every((k) => checked.has(k)),
    inFive: screen.includes(best.key),
    spent: result.spentCopper,
    dps: result.comparison.candidateDps,
    lots: result.purchases.map((p) => p.auctionId).sort(),
    receipt,
  };
}

// Offline experiment. Keep pair measurements outside the prediction step.
// Count only purchases for recall so keeping existing gear cannot inflate it.
export function screenPair(domain, mode, stage, method) {
  const singles = domain.scores[stage][mode];
  const reference = domain.scores.finalist[mode];
  const baseline = singles.get("").dps;
  const truth = reference.get("").dps;
  const variants = new Map();
  for (const choice of domain.choices) {
    if (!choice.key) continue;
    const prior = variants.get(choice.key);
    if (prior && prior.cost <= choice.cost) continue;
    const values = choice.items.map((o) => singles.get(o.variantKey).dps);
    let predicted = values[0];
    if (values.length === 2) {
      predicted = method === "add" ? values[0] + values[1] - baseline : (values[0] * values[1]) / baseline;
    }
    variants.set(choice.key, { key: choice.key, cost: choice.cost, predicted, pair: values.length === 2 });
  }
  const rows = [...variants.values()].map((row) => ({ ...row, actual: reference.get(row.key).dps }));
  const pairs = rows.filter((row) => row.pair);
  const errors = pairs.map((row) => Math.abs(row.predicted / row.actual - 1) * 100);
  const gain = pairs.map((row) => 100 * Math.abs(row.predicted / baseline - row.actual / truth));
  const rank = (field) => (a, b) => b[field] - a[field] || a.cost - b.cost || a.key.localeCompare(b.key);
  const budgets = [...new Set(rows.map((r) => r.cost))].sort((a, b) => a - b);
  let first = 0,
    hit = 0,
    worstLoss = 0,
    maxExtra = 0;
  for (const budget of budgets) {
    const available = rows.filter((r) => r.cost <= budget);
    const [winner] = available.sort(rank("actual"));
    const top = available.sort(rank("predicted")).slice(0, 5);
    if (top[0] === winner) first++;
    if (top.includes(winner)) hit++;
    const verified = Math.max(truth, ...top.map((r) => r.actual));
    worstLoss = Math.max(worstLoss, (100 * (Math.max(truth, winner.actual) - verified)) / truth);
    maxExtra = Math.max(maxExtra, top.filter((r) => r.pair || stage === "candidate").length);
  }
  return {
    mode,
    stage,
    method,
    prices: budgets.length,
    first,
    hit,
    worstLoss,
    maxExtra,
    mae: gain.reduce((a, b) => a + b) / gain.length,
    maxError: Math.max(...errors),
  };
}
