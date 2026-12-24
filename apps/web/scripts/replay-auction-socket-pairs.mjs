// Offline only. Never refresh the historical prices against a live realm.
import assert from "node:assert/strict";
import { marketDpsShortlist, verifyMarketCandidates } from "../lib/wow/auctionGearMarketFinal.ts";
import { screenSockets } from "./screen-auction-socket-pairs.mjs";
import { hash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { prepareEversong, readEversongEvidence } from "./replay-auction-eversong.mjs";
import { pairDomain } from "./replay-auction-eversong-pair.mjs";
import { gemEvidence } from "./replay-auction-eversong-gems.mjs";
import { receiptChecker } from "./replay-auction-receipt.mjs";
import { createAuctionBudgetFrontier } from "../lib/wow/auctionGearBudgetFrontier.ts";
import { evaluateAuctionEnhancementStage } from "../lib/wow/auctionGearEnhancementStage.ts";
import { advanceAuctionGearExhaustiveEnhancements } from "../lib/wow/auctionGearExhaustiveEnhancements.ts";
import { customizedAuctionGearOptions } from "../lib/wow/auctionGearEnhancedConfiguration.ts";
import {
  nativeGearSimulationMeasurement,
  prepareGearLoadout,
  compareGearSimulationResults,
} from "../lib/wow/gearSimulation.ts";

const fixture = new URL("../tests/auction/completion/fixtures/eversong/", import.meta.url);
const read = (name) => readFileSync(new URL(name, fixture), "utf8");
const prep = () => ["neck100-v3", "shoulder500"].map(prepareEversong);
const sources = (axes) => [
  ...axes.map((a) => a.input.sha256),
  hash(
    "sha256",
    readFileSync(
      new URL(
        "../../../reports/2026-11-16/auction-live-enhanced-performance/neck100-v3-serial-checkpoint.json",
        import.meta.url,
      ),
    ),
  ),
];
const engine = "SimulationCraft 1210-01 · 18428cd";
const constants = { engine, iterations: 750, confidence: 95 };
function compact(dir) {
  const axes = prep();
  const header = { sources: sources(axes), ...constants };
  const files = ["owned"];
  for (const o of axes[0].snapshot.options) {
    if (o.candidate.variants[0].resolution.enhancements.socketCount)
      for (const mode of ["empty", "equipped"]) files.push(mode + "." + o.variantKey.split(":")[1]);
  }
  assert.equal(files.length, 9);
  const rows = [JSON.stringify(header)];
  for (const name of files) {
    const batch = JSON.parse(readFileSync(join(dir, "sockets." + name + ".json")));
    assert.equal(batch.mode, name.split(".")[0]);
    assert.deepEqual(batch.sources, header.sources);
    const entries = Object.entries(batch.scores);
    assert.equal(entries.length, batch.mode === "equipped" ? 75 : 450);
    for (const [key, score] of entries) {
      const { dps, dpsMean, dpsError, ...metadata } = score;
      assert.deepEqual(metadata, constants);
      assert.equal(Math.round(dpsMean), dps);
      assert.ok(dpsMean > 0 && dpsError >= 0);
      rows.push(JSON.stringify([batch.mode, key, dpsMean, dpsError]));
    }
  }
  return rows.join("\n") + "\n";
}

function readScores(raw, axes) {
  const [first, ...lines] = raw.trimEnd().split("\n");
  assert.deepEqual(JSON.parse(first), { sources: sources(axes), ...constants });
  const scores = new Map();
  for (const line of lines) {
    const [mode, k, dps, dpsError] = JSON.parse(line);
    const id = mode + ":" + k;
    assert.ok(!scores.has(id));
    scores.set(
      id,
      nativeGearSimulationMeasurement({ ...constants, dpsMean: dps, dps: Math.round(dps), dpsError }),
    );
  }
  assert.equal(scores.size, 2550);
  return scores;
}

export function socketDomain(mode, raw = read("sockets.measurements.jsonl")) {
  assert.ok(["equipped", "empty"].includes(mode));
  const axes = prep();
  const { equipment, encounter } = axes[0].snapshot;
  const [candidate, finalist] = ["candidate", "finalist"].map((s) =>
    JSON.parse(read("pair.auction-" + s + ".json")),
  );
  const singles = ["neck100-v3", "shoulder500"].map(
    (n) => readEversongEvidence(read(n + ".measurements.jsonl")).full,
  );
  const domain = pairDomain(candidate, finalist, singles);
  const { quotes, costs } = gemEvidence();
  assert.equal(quotes.sourceUpdatedAt, domain.market.sourceUpdatedAt);
  const gems = readScores(raw, axes);
  // M21 independently measured all affordable singles at 100 gold.
  const prior = JSON.parse(read("neck100-v3.gems.json"));
  assert.equal(prior.sha256, axes[0].input.sha256);
  assert.equal(costs.rows.length, 53);
  for (const row of costs.rows) {
    const gem = row.gearChanges[0].gemIds[0];
    const earlier = nativeGearSimulationMeasurement(prior.scores[row.mechanicalKey]);
    for (const bill of row.affordablePhysicalOptions) {
      const o = domain.options.find((o) => o.id === bill.optionId);
      assert.deepEqual(gems.get("equipped:" + o.variantKey + "/" + gem), earlier);
    }
  }
  const actor =
    mode === "equipped"
      ? equipment
      : { equipped_items: equipment.equipped_items.filter((o) => !domain.selectedSlots.includes(o.slot.type)) };
  const loadout =
    mode === "equipped"
      ? domain.loadout
      : domain.loadout.filter((o) => !domain.selectedSlots.includes(o.slotType));
  return {
    ...domain,
    mode,
    loadout,
    equipment: actor,
    encounter,
    quotes,
    gems,
    baseline: domain.scores.finalist[mode].get(""),
    sources: sources(axes),
  };
}

const idOf = (items) =>
  items
    .slice()
    .sort((a, b) => a.candidate.slotType.localeCompare(b.candidate.slotType))
    .map((o) => o.variantKey)
    .join("+");
function score(domain, items, gem) {
  const key = idOf(items);
  if (!gem) return domain.scores.finalist[domain.mode].get(key);
  const host = items.find((o) => o.candidate.slotType === "NECK");
  const kind = !host ? "owned" : items.length === 2 ? "empty" : domain.mode;
  const id = kind + ":" + key + "/" + gem;
  const value = domain.gems.get(id);
  assert.ok(value, id);
  return value;
}

// Independent enumeration. Prices come directly from the archived ladders,
// without using the optimizer or its cost functions.
export function enumerateSocketPairs(domain) {
  const rows = [];
  for (const { items, cost } of domain.choices) {
    const neck = items.find((o) => o.candidate.slotType === "NECK");
    const socket = neck ? [240948, 258911].includes(neck.candidate.itemId) : domain.mode === "equipped";
    const add = (gem, copper) => {
      const simulation = score(domain, items, gem);
      const comparison = compareGearSimulationResults(domain.baseline, simulation);
      rows.push({
        items,
        gem,
        cost: cost + copper,
        dps: simulation.dps,
        confirmed: comparison.deltaDps > 0 && comparison.uncertainty.significant,
      });
    };
    add(0, 0);
    if (!socket) continue;
    for (const [gem, { ladder }] of Object.entries(domain.quotes.prices)) {
      const price = Math.min(...ladder.filter(([, units]) => units >= 1).map(([price]) => price));
      if (Number.isFinite(price)) add(Number(gem), price);
    }
  }
  return rows;
}

function stageInput(domain, budgetCopper) {
  const { equipment, loadout, specId, market, baseline, encounter, selectedSlots, quotes } = domain;
  return {
    equipment,
    loadout,
    specId,
    level: 90,
    region: market.region,
    engine,
    baseline,
    encounter,
    selectedSlots,
    budgetCopper,
    objective: "dps",
    profileFingerprint: domain.sources.join("/") + domain.mode,
    signal: new AbortController().signal,
    shouldYield: () => false,
    exhaustive: true,
    simulationConcurrency: 2,
    simulationBatchSize: 10,
    simulationOwnedBatch: true,
    quote: async () => quotes,
    simulate: async () => assert.fail("expected configuration"),
    simulateConfiguration: async (items, config) => {
      const customized = customizedAuctionGearOptions(items, config);
      const { changes } = prepareGearLoadout({ selections: customized, equipment, loadout, specId });
      assert.ok(config.consumables.length <= 1);
      const gem = config.consumables[0]?.itemId ?? 0;
      if (gem) {
        const purchase = changes.find((c) => c.slot === "neck");
        if (purchase) assert.deepEqual(purchase.gemIds, [gem]);
        else
          assert.deepEqual(config.ownedChanges, [
            { slotType: "NECK", itemId: 273781, gems: [{ index: 0, itemId: gem }] },
          ]);
      }
      return score(domain, items, gem);
    },
  };
}

const signature = (items, gem) =>
  items
    .map((o) => o.auctionId)
    .sort()
    .join("+") +
  "/" +
  gem;
function receipt(row, budgetCopper) {
  const { itemsCopper, totalCopper } = row.configuration;
  return { budgetCopper, result: { purchases: row.purchases, itemsCopper, totalCopper, enhancement: row } };
}
async function historical(domain, run) {
  const now = Date.now;
  try {
    Date.now = () => Date.parse(domain.quotes.fetchedAt);
    return await run();
  } finally {
    Date.now = now;
  }
}

// Drive the real enhancement stage once per physical cart, retaining only
// the two price curves. The exhaustive oracle above stays independent.
export async function collectSocketFrontier(domain, expected) {
  const ceiling = Math.max(...expected.map((r) => r.cost));
  const index = createAuctionBudgetFrontier(domain.baseline, ceiling);
  const shortlist = marketDpsShortlist();
  const pending = new Map(expected.map((r) => [signature(r.items, r.gem), r]));
  assert.equal(pending.size, expected.length);
  const bill = receiptChecker(domain.market.offers, domain.quotes.prices);
  const missing = new Set();
  const input = stageInput(domain, ceiling);
  const started = performance.now();
  await historical(domain, async () => {
    for (const { items } of domain.choices) {
      const state = { checkpoints: {} };
      let result;
      for (let turn = 0; turn < 100; turn++) {
        result = await evaluateAuctionEnhancementStage({
          ...input,
          state,
          finalists: [{ label: "exhaustive", options: items }],
          onPriceDependencies: (ids) => {
            for (const id of ids) if (!domain.quotes.prices[id]) missing.add(id);
          },
          onMeasured: (config, describe) => {
            const row = describe();
            const key = signature(row.purchases, config.consumables[0]?.itemId ?? 0);
            const ref = pending.get(key);
            assert.ok(ref, key);
            assert.equal(config.totalCopper, ref.cost);
            assert.equal(row.simulation.dps, ref.dps);
            assert.ok(bill(receipt(row, ceiling)).exact, key);
            index.observe(row);
            shortlist.offer(config, () => row, row.simulation);
            pending.delete(key);
          },
        });
        if (result.complete) break;
      }
      assert.equal(result.status, "ready", JSON.stringify(result.reasons));
    }
  });
  assert.equal(pending.size, 0, JSON.stringify([...pending.keys()].slice(0, 5)));
  return {
    frontier: index.finish(),
    top: shortlist.best,
    missing: missing.size,
    ceiling,
    elapsedMs: performance.now() - started,
  };
}

export function verifySocketFrontier(domain, expected, frontier) {
  const thresholds = [...new Set(expected.flatMap((row) => [row.cost, Math.max(0, row.cost - 1)]))].sort(
    (a, b) => a - b,
  );
  const baseline = domain.baseline.dps;
  const rows = expected.filter((r) => r.dps > baseline).sort((a, b) => b.dps - a.dps || a.cost - b.cost);
  const check = receiptChecker(domain.market.offers, domain.quotes.prices);
  let better = 0,
    changed = 0,
    gemOnly = 0,
    paired = 0,
    confirmed = 0;
  const transitions = [];
  let last;
  for (const budget of thresholds) {
    const actual = frontier.at(budget);
    for (const kind of ["measured", "confirmed"]) {
      const winner = rows.find((r) => r.cost <= budget && (kind === "measured" || r.confirmed));
      const row = actual[kind];
      if (!winner) {
        assert.equal(row, undefined);
        continue;
      }
      assert.ok(row);
      assert.equal(row.simulation.dps, winner.dps);
      assert.equal(row.configuration.totalCopper, winner.cost);
      assert.ok(check(receipt(row, budget)).exact);
    }
    const row = actual.measured;
    if (!row) continue;
    const plain = rows.find((r) => r.cost <= budget && !r.gem);
    const ids = row.purchases.map((p) => p.auctionId).sort();
    const gem = row.configuration.consumables[0]?.itemId ?? 0;
    if (row.simulation.dps > (plain?.dps ?? baseline)) better++;
    if (
      ids.join() !==
      (plain?.items ?? [])
        .map((o) => o.auctionId)
        .sort()
        .join()
    )
      changed++;
    if (gem && !ids.length) gemOnly++;
    if (gem && ids.length === 2) paired++;
    if (actual.confirmed) confirmed++;
    if (last !== row.configuration.key) {
      transitions.push({
        cost: row.configuration.totalCopper,
        gem,
        ids,
        dps: row.simulation.dps,
        significant: row.comparison.uncertainty.significant,
      });
      last = row.configuration.key;
    }
  }
  return { budgets: thresholds.length, better, changed, gemOnly, paired, confirmed, transitions };
}

// Check the normal multi-slot cursor, including serialized resumptions,
// separately from the price index and the independent Cartesian product.
export async function replaySocketCursor(domain, budgetCopper, frontier, previous) {
  const input = stageInput(domain, budgetCopper);
  const options = domain.options.filter((o) => o.costCopper <= budgetCopper);
  const expected = frontier.at(budgetCopper);
  return historical(domain, async () => {
    let state = previous;
    for (let turn = 1; turn <= 5000; turn++) {
      const next = await advanceAuctionGearExhaustiveEnhancements({ ...input, options, state, onState: () => {} });
      state = next.state;
      if (!next.result.complete) {
        if (turn % 7 === 0) state = JSON.parse(JSON.stringify(state));
        continue;
      }
      const measured = state.measured?.recommendation;
      const confirmed = state.dps?.recommendation;
      assert.equal(measured?.simulation.dps, expected.measured?.simulation.dps ?? domain.baseline.dps);
      assert.equal(measured?.configuration.totalCopper, expected.measured?.configuration.totalCopper ?? 0);
      assert.equal(confirmed?.simulation.dps, expected.confirmed?.simulation.dps);
      assert.equal(confirmed?.configuration.totalCopper, expected.confirmed?.configuration.totalCopper);
      const check = receiptChecker(domain.market.offers, domain.quotes.prices);
      for (const r of next.result.recommendations) assert.ok(check(receipt(r, budgetCopper)).exact);
      return {
        checkpoint: state,
        turn,
        coverage: next.result.commodityCoverage,
        equipment: state.equipmentChecked,
        status: next.result.status,
        reasons: next.result.reasons,
      };
    }
    assert.fail("enhancement traversal did not finish");
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const dir = process.argv[2];
  const raw = dir ? compact(dir) : undefined;
  for (const mode of ["equipped", "empty"]) {
    const domain = socketDomain(mode, raw);
    const rows = enumerateSocketPairs(domain);
    const { frontier, top, ceiling, elapsedMs, missing } = await collectSocketFrontier(domain, rows);
    const audit = verifySocketFrontier(domain, rows, frontier);
    const { checkpoint, ...cursor } = await replaySocketCursor(domain, ceiling, frontier);
    const confirm =
      mode === "equipped"
        ? await confirmOwned(
            domain,
            top,
            ceiling,
            dir ? JSON.parse(readFileSync(join(dir, "sockets.confirm.json"))) : undefined,
          )
        : undefined;
    const withdrawn = await withdrawSocketGem(domain, rows, ceiling, frontier, checkpoint);
    const transfer = ["add", "multiply"].map((method) => screenSockets(rows, mode, method));
    console.log(
      JSON.stringify({
        mode,
        count: rows.length,
        ceiling,
        elapsedMs,
        missing,
        ...audit,
        cursor,
        transfer,
        confirm,
        withdrawn,
      }),
    );
  }
  if (dir) writeFileSync(join(dir, "sockets.measurements.jsonl"), raw);
}

// A controlled stock-out, not a second historical snapshot. Expire the
// quote cache and keep the original market update time for the replay.
export async function withdrawSocketGem(domain, rows, budgetCopper, frontier, previous) {
  const leader = frontier.at(budgetCopper).measured;
  const [gem] = leader.configuration.consumables;
  assert.ok(gem);
  const quotes = structuredClone(domain.quotes);
  delete quotes.prices[gem.itemId];
  quotes.fetchedAt = new Date(Date.parse(quotes.fetchedAt) + 61000).toISOString();
  const bill = receiptChecker(domain.market.offers, quotes.prices);
  const invalid = bill(receipt(leader, budgetCopper));
  assert.equal(invalid.exact, false);
  assert.equal(invalid.budgetStatus, "unknown");
  assert.ok(invalid.rows.some((r) => r.status === "missing"));
  const available = rows
    .filter((r) => r.gem !== gem.itemId && r.cost <= budgetCopper)
    .sort((a, b) => b.dps - a.dps || a.cost - b.cost);
  const observed = available.find((r) => r.dps > domain.baseline.dps);
  const confirmed = available.find((r) => r.confirmed);
  const asResult = (row) => row && { configuration: { totalCopper: row.cost }, simulation: { dps: row.dps } };
  const expected = { at: () => ({ measured: asResult(observed), confirmed: asResult(confirmed) }) };
  const { checkpoint, turn } = await replaySocketCursor(
    { ...domain, quotes },
    budgetCopper,
    expected,
    JSON.parse(JSON.stringify(previous)),
  );
  assert.equal(checkpoint.stage.quotes.fetchedAt, quotes.fetchedAt);
  return { removed: gem.itemId, replacement: observed?.gem, turn, spent: observed?.cost };
}

// Validate the market decision independently of the raw peak. In this
// archive the five best purchases all use the empty socket on the worn neck.
export async function confirmOwned(domain, top, budgetCopper, control = JSON.parse(read("sockets.confirm.json"))) {
  assert.equal(domain.mode, "equipped");
  assert.equal(top.length, 5);
  assert.deepEqual(control.sources, domain.sources);
  const { market, quotes, options } = domain;
  const ids = [0, ...Object.keys(quotes.prices).map(Number)];
  assert.equal(Object.keys(control.scores).length, ids.length);
  const direct = new Map(
    ids.map((id) => {
      const value = nativeGearSimulationMeasurement(control.scores[id]);
      assert.equal(value.iterations, 2000);
      assert.equal(value.engine, engine);
      return [id, value];
    }),
  );
  const gems = ids.slice(1);
  const price = (id) => quotes.prices[id].ladder[0][0];
  const orderedBy = (get) => (a, b) => get(b).dps - get(a).dps || price(a) - price(b) || a - b;
  const sorted = gems.slice().sort(orderedBy((id) => direct.get(id)));
  const screen = gems.slice().sort(orderedBy((id) => score(domain, [], id)));
  const prices = new Set(gems.map(price));
  let first = 0,
    hit = 0,
    maxLoss = 0,
    significantLosses = 0,
    maxGapInErrors = 0;
  for (const budget of prices) {
    const shortlist = screen.filter((id) => price(id) <= budget).slice(0, 5);
    const best = sorted.find((id) => price(id) <= budget);
    if (shortlist[0] === best) first++;
    if (shortlist.includes(best)) hit++;
    const [verified] = [0, ...shortlist].map((id) => direct.get(id)).sort((a, b) => b.dps - a.dps);
    const gap = compareGearSimulationResults(verified, direct.get(best));
    if (gap.deltaDps > 0 && gap.uncertainty.significant) significantLosses++;
    maxGapInErrors = Math.max(
      maxGapInErrors,
      gap.deltaDps / Math.hypot(verified.dpsError, direct.get(best).dpsError),
    );
    maxLoss = Math.max(maxLoss, (100 * gap.deltaDps) / direct.get(0).dps);
  }
  const drift = gems.map((id) => {
    const a = score(domain, [], id).dps;
    const b = direct.get(id).dps;
    return {
      gain: 100 * Math.abs(a / domain.baseline.dps - b / direct.get(0).dps),
      relative: 100 * Math.abs(a / b - 1),
    };
  });
  const driftStats = {
    prices: prices.size,
    first,
    hit,
    maxLoss,
    significantLosses,
    maxGapInErrors,
    gainMae: drift.reduce((s, v) => s + v.gain, 0) / drift.length,
    maxDpsError: Math.max(...drift.map((row) => row.relative)),
  };
  const selected = top.map((row) => {
    assert.equal(row.purchases.length, 0);
    assert.equal(row.configuration.ownedChanges?.length, 1);
    return row.configuration.ownedChanges[0].gems[0].itemId;
  });
  const seen = { finalist: [], confirm: [] };
  const context = {
    input: { objective: "dps", budgetCopper },
    character: { region: "eu" },
    market,
    profileFingerprint: domain.sources.join("/"),
    currentBySlot: new Map(),
    simulate: async (items, signal, owned, mode) => {
      signal.throwIfAborted();
      assert.equal(items.length, 0);
      const gem = owned?.[0]?.gems[0].itemId ?? 0;
      if (gem) assert.ok(selected.includes(gem));
      seen[mode].push(gem);
      return mode === "confirm" ? direct.get(gem) : score(domain, items, gem);
    },
  };
  const candidates = {
    profile: context.profileFingerprint,
    market: market.id,
    stage: { recommendations: top, reasons: [] },
    validUntil: 0,
  };
  const decision = await historical(domain, () =>
    verifyMarketCandidates(
      context,
      options,
      { candidates, reasons: new Set() },
      new AbortController().signal,
      async () => quotes,
    ),
  );
  assert.deepEqual(seen.finalist, [0, ...selected]);
  const verify = receiptChecker(market.offers, quotes.prices);
  for (const row of [...decision.recommendations, ...(decision.comparablePurchases ?? [])])
    assert.ok(verify(receipt(row, budgetCopper)).exact);
  const winner = sorted[0];
  const cheapest = gems
    .filter((id) => {
      const comparison = compareGearSimulationResults(direct.get(0), direct.get(id));
      return comparison.deltaDps > 0 && comparison.uncertainty.significant;
    })
    .sort((a, b) => price(a) - price(b))[0];
  return {
    selected,
    confirmed: seen.confirm,
    baseline: direct.get(0).dps,
    winner,
    dps: direct.get(winner).dps,
    cheapest: { gem: cheapest, copper: price(cheapest), dps: direct.get(cheapest).dps },
    winnerInFive: selected.includes(winner),
    driftStats,
    reasons: decision.reasons,
    recommendations: decision.recommendations.length,
    comparable: (decision.comparablePurchases ?? []).map((r) => [
      r.configuration.totalCopper,
      r.configuration.consumables[0].itemId,
      r.simulation.dps,
    ]),
  };
}
