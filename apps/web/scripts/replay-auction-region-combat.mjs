import { projectOwnedSockets } from "./replay-auction-diamonds.mjs";
import { refineEnhancementLeaders } from "../lib/wow/auctionEnhancementLeaders.ts";
import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { archive, readMarket, prepareRegion, prepareReferences } from "./replay-auction-region.mjs";
import { auctionVariantKey, resolvedAuctionVariant } from "../lib/wow/auctionItemVariant.ts";
import { nativeMatchesItemReference } from "../lib/wow/auctionItemReference.ts";
import { nativeGearSimulationMeasurement, compareGearSimulationResults } from "../lib/wow/gearSimulation.ts";
import { marketDpsShortlist } from "../lib/wow/auctionGearMarketFinal.ts";
import { auctionGearPurchase } from "../lib/wow/auctionGearPlanner.ts";
import { exactCommodityQuote } from "../lib/wow/auctionGearCost.ts";
import { receiptChecker } from "./replay-auction-receipt.mjs";
import { socketDomain } from "./replay-auction-socket-pairs.mjs";
import { compareStreams, streamInputs } from "./replay-auction-socket-streams.mjs";

const fixture = (name) => JSON.parse(readFileSync(join(archive, name + ".json")));
const engine = "SimulationCraft 1210-01 · 18428cd";
const gems = [240971, 240983];
export function measurements(raw) {
  assert.deepEqual(
    raw.map((d) => d.iterations),
    [100, 750],
  );
  return raw.map((d) => {
    const m = nativeGearSimulationMeasurement(d);
    assert.ok(m.engine === engine && !m.simcModelWarningV1);
    return m;
  });
}
export function loadRegionScores(region) {
  const refs = fixture("references"),
    proof = fixture("refs.scores");
  const prepared = prepareReferences(refs);
  assert.equal(proof.sha256, prepared.sha256);
  assert.deepEqual(
    proof.variants.map((v) => v.key),
    prepared.variants.map((v) => v.key),
  );
  for (const [i, v] of proof.variants.entries()) assert.ok(nativeMatchesItemReference(refs[i], v));
  const input = prepareRegion(region);
  const base = fixture("region.scores"),
    enhanced = fixture("region.gems"),
    owned = fixture("region.owned");
  for (const data of [base, enhanced, owned]) assert.equal(data.sha256, input.sha256);
  assert.deepEqual(enhanced.variants, base.variants);
  assert.deepEqual(
    base.variants.map((v) => v.key),
    input.variants.map((v) => v.key),
  );
  const variants = new Map(base.variants.map((v) => [v.key, v]));
  const scores = new Map();
  for (const { key, gem, scores: raw } of [...base.results, ...enhanced.results]) {
    const id = key + "/" + gem;
    assert.ok(!scores.has(id));
    scores.set(id, measurements(raw));
  }
  for (const id of gems) scores.set("equipped/" + id, measurements(owned.scores[id]));
  assert.equal(scores.size, variants.size * 3 + 4);
  return { variants, scores, sha256: input.sha256, itemIds: new Set(base.variants.map((v) => v.itemId)) };
}
function receipt(option, gem, prices) {
  const purchases = option ? [auctionGearPurchase(option)] : [];
  const itemsCopper = option?.costCopper ?? 0;
  const quote = gem ? exactCommodityQuote(prices[gem].ladder, 1) : null;
  if (gem) assert.equal(quote.missingQuantity, 0);
  const totalCopper = itemsCopper + (quote?.totalCopper ?? 0);
  const consumables = gem
    ? [
        {
          itemId: gem,
          kind: "gem",
          quantity: 1,
          quotedCopper: quote.totalCopper,
          levels: quote.levels,
          missingQuantity: 0,
        },
      ]
    : [];
  const configuration = {
    status: "priced",
    key: (option?.variantKey ?? "equipped") + "/" + gem,
    itemsCopper,
    totalCopper,
    consumables,
    slots: option
      ? [
          {
            slotType: "NECK",
            variantKey: option.variantKey,
            enchantId: 0,
            gemIds: gem ? [gem] : Array(option.candidate.variants[0].resolution.enhancements.socketCount).fill(0),
          },
        ]
      : [],
    ownedChanges: !option && gem ? [{ slotType: "NECK", itemId: 273781, gems: [{ index: 0, itemId: gem }] }] : [],
  };
  return { purchases, itemsCopper, totalCopper, enhancement: { configuration } };
}

export function rowsFor(market, prices, model) {
  const rows = [];
  const check = receiptChecker(market.offers, prices);
  function add(option, gem) {
    const result = receipt(option, gem, prices);
    const { configuration } = result.enhancement;
    const cost = result.totalCopper;
    const scores = model.scores.get(configuration.key);
    assert.ok(scores);
    assert.ok(check({ budgetCopper: cost, result }).exact);
    assert.throws(() => check({ budgetCopper: cost - 1, result }), /invalid_receipt/);
    rows.push({ option, configuration, result, cost, scores, gem, auction: option?.auctionId ?? 0 });
  }
  for (const lot of market.offers) {
    if (!model.itemIds.has(lot.itemId)) continue;
    const key = auctionVariantKey(lot),
      native = model.variants.get(key);
    if (model.candidates && !model.candidates.has(key)) continue;
    const variant = resolvedAuctionVariant(lot, native, engine);
    assert.equal(native.itemClassId, 4);
    assert.equal(native.inventoryType, 2);
    assert.ok(native.itemLevel > 0 && native.requiredLevel <= 90 && native.metadataVersion === 3);
    const socket = native.itemLevel >= 80 && native.enhancements.socketCount > 0;
    if (socket) assert.deepEqual(native.enhancements.socketColors, [14, 0, 0]);
    assert.equal(native.enhancements.requiredProfessionId, 0);
    const option = {
      id: String(lot.auctionId),
      auctionId: lot.auctionId,
      variantKey: key,
      quantity: lot.quantity,
      costCopper: lot.buyoutCopper,
      candidate: {
        ...model.candidates?.get(key),
        slotType: "NECK",
        itemId: lot.itemId,
        itemClassId: 4,
        constraints: model.candidates?.get(key)?.constraints ?? { requiredLevel: native.requiredLevel },
        variants: [variant],
      },
    };
    for (const gem of socket ? [0, ...gems] : [0]) add(option, gem);
  }
  for (const gem of gems) add(null, gem);
  return rows;
}

function rank(rows, mode, scores) {
  const baseline = scores.get(mode + "/0");
  const order = (i) => (a, b) =>
    b.scores[i].dps - a.scores[i].dps || a.cost - b.cost || a.configuration.key.localeCompare(b.configuration.key);
  const sorted = rows
    .filter((r) => r.auction || mode === "equipped")
    .sort((a, b) => a.cost - b.cost || a.auction - b.auction);
  const shortlist = marketDpsShortlist();
  let hits = 0,
    thresholds = 0,
    first = 0,
    keep = 0,
    worstLoss = 0;
  const winners = [];
  for (const [index, row] of sorted.entries()) {
    shortlist.offer(row.configuration, () => ({ ...row, simulation: row.scores[0] }), row.scores[0]);
    if (row.cost === sorted[index + 1]?.cost) continue;
    thresholds++;
    const available = sorted.slice(0, index + 1);
    const brute = [
      ...new Map(
        available
          .slice()
          .reverse()
          .map((r) => [r.configuration.key, r]),
      ).values(),
    ];
    const predicted = brute.slice().sort(order(0)).slice(0, 5);
    assert.deepEqual(
      shortlist.best.map((r) => [r.configuration.key, r.cost]),
      predicted.map((r) => [r.configuration.key, r.cost]),
    );
    const winner = brute.sort(order(1))[0];
    const verified = shortlist.best.slice().sort(order(1))[0];
    if (winner.scores[1].dps <= baseline[1].dps) keep++;
    if (predicted[0].configuration.key === winner.configuration.key) first++;
    if (verified.configuration.key === winner.configuration.key) hits++;
    const delta =
      Math.max(baseline[1].dps, winner.scores[1].dps) - Math.max(baseline[1].dps, verified.scores[1].dps);
    worstLoss = Math.max(worstLoss, (100 * delta) / baseline[1].dps);
    if (winner.scores[1].dps > baseline[1].dps && winners.at(-1)?.key !== winner.configuration.key)
      winners.push({
        key: winner.configuration.key,
        auction: winner.auction,
        gem: winner.gem,
        cost: winner.cost,
        dps: winner.scores[1].dps,
      });
  }
  return {
    mode,
    shortlist: shortlist.best.map((r) => r.configuration.key),
    thresholds,
    hits,
    first,
    keep,
    worstLoss,
    transitions: winners.length,
    baseline: baseline[1].dps,
    winner: winners.at(-1),
  };
}

export function confirmRegion(
  region,
  summary,
  confirmation = fixture("region.confirm"),
  model = loadRegionScores(region),
  iterations = 2000,
) {
  assert.equal(confirmation.sha256, model.sha256);
  const keys = [
    ...new Set(summary.flatMap((r) => r.ranks.flatMap((row) => [row.mode + "/0", ...row.shortlist]))),
  ].sort();
  assert.deepEqual(Object.keys(confirmation.scores).sort(), keys);
  const measured = new Map(
    keys.map((key) => {
      const m = nativeGearSimulationMeasurement(confirmation.scores[key]);
      assert.ok(m.iterations === iterations && m.engine === engine && !m.simcModelWarningV1);
      return [key, m];
    }),
  );
  return summary.flatMap(({ realm, ranks }) => {
    const market = region.realms.get(realm);
    const rows = rowsFor(market, region.prices, model);
    return ranks.map(({ mode, shortlist, winner }) => {
      const control = mode + "/0";
      const cost = (key) =>
        key === control ? 0 : Math.min(...rows.filter((r) => r.configuration.key === key).map((r) => r.cost));
      const [leader, next] = [control, ...shortlist].sort(
        (a, b) => measured.get(b).dps - measured.get(a).dps || cost(a) - cost(b),
      );
      const a = measured.get(leader),
        b = measured.get(next);
      const gap = compareGearSimulationResults(b, a);
      return {
        realm,
        mode,
        leader,
        cost: cost(leader),
        dps: a.dps,
        baseline: measured.get(control).dps,
        retained: leader === (winner?.key ?? control),
        gap: gap.deltaDps,
        clear: gap.deltaDps > 3.6 * Math.hypot(a.dpsError, b.dpsError),
      };
    });
  });
}

// Replay adaptive production refinement against the native measurements.
// The all-five confirmation above is an independent diagnostic.
export async function decisions(
  region,
  summary,
  confirmed = fixture("region.confirm"),
  model = loadRegionScores(region),
) {
  assert.equal(confirmed.sha256, model.sha256);
  const output = [];
  const now = Date.now;
  try {
    for (const { realm, ranks } of summary) {
      const market = region.realms.get(realm);
      Date.now = () => Date.parse(market.fetchedAt);
      const rows = rowsFor(market, region.prices, model);
      for (const { mode, shortlist, budgetCopper } of ranks) {
        const selected = shortlist.map(
          (k) =>
            rows
              .filter((r) => r.configuration.key === k)
              .sort((a, b) => a.cost - b.cost || a.auction - b.auction)[0],
        );
        assert.ok(selected.every((r) => r.cost <= (budgetCopper ?? Infinity)));
        const profile = mode + ":" + confirmed.sha256;
        const recommendations = selected.map((r) => ({
          configuration: r.configuration,
          optionIds: r.option ? [r.option.id] : [],
          purchases: r.result.purchases,
          simulation: r.scores[0],
        }));
        const saved = { market: market.id, profile, stage: { recommendations, reasons: [] }, validUntil: 0 };
        const calls = { finalist: [], confirm: [] };
        const context = {
          input: { objective: "dps", budgetCopper: budgetCopper ?? Math.max(...rows.map((r) => r.cost)) },
          market,
          profileFingerprint: profile,
          simulate: async (items, signal, owned, precision) => {
            const gem = items[0]?.customization?.gemIds?.[0] ?? owned?.[0]?.gems[0]?.itemId ?? 0;
            const key = (items[0]?.variantKey ?? mode) + "/" + gem;
            calls[precision].push(key);
            return precision === "confirm"
              ? confirmed.measured
                ? confirmed.measured.get(key)
                : nativeGearSimulationMeasurement(confirmed.scores[key])
              : model.scores.get(key)[1];
          },
        };
        const options = selected.map((r) => r.option).filter(Boolean);
        const decision = await refineEnhancementLeaders(
          saved,
          context,
          options,
          new AbortController().signal,
          true,
        );
        assert.deepEqual(calls.finalist, [mode + "/0", ...shortlist]);
        output.push({
          realm,
          mode,
          ...(budgetCopper !== undefined
            ? { budgetCopper, purchase: decision?.stage.recommendations[0]?.configuration.key }
            : {}),
          confirmed: calls.confirm.length,
          reasons: decision?.stage.reasons,
          recommendations: decision?.stage.recommendations.length ?? 0,
        });
      }
    }
  } finally {
    Date.now = now;
  }
  return output;
}
export function rankRegion(region, model) {
  const summary = [];
  for (const market of region.realms.values()) {
    const rows = rowsFor(market, region.prices, model);
    summary.push({
      realm: market.connectedRealmId,
      receipts: rows.length,
      ranks: ["empty", "equipped"].map((mode) => rank(rows, mode, model.scores)),
    });
  }
  return summary;
}
export function replayRegion(region) {
  const model = loadRegionScores(region);
  const summary = rankRegion(region, model);
  const domain = socketDomain("equipped"),
    streams = streamInputs(domain);
  for (const id of gems) assert.deepEqual(model.scores.get("equipped/" + id)[1], streams.original.get(id));
  const ids = Object.keys(domain.quotes.prices);
  const changed = ids.filter(
    (id) => region.prices[id].ladder[0][0] !== domain.quotes.prices[id].ladder[0][0],
  ).length;
  const refreshed = {
    ...domain,
    quotes: { prices: Object.fromEntries(ids.map((id) => [id, region.prices[id]])) },
  };
  const trials = [];
  for (const source of ["original", "first"]) {
    const mixed = projectOwnedSockets(refreshed, streams[source]);
    for (const target of ["confirm", "second"]) {
      const { prices, hit, first, worstLoss, significantLosses, mae, maxError } = compareStreams(
        refreshed,
        mixed,
        streams[target],
      );
      trials.push({ source, target, prices, hit, first, worstLoss, significantLosses, mae, maxError });
    }
  }
  return { summary, changed, trials };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const start = performance.now();
  const region = readMarket();
  const loadMs = performance.now() - start;
  const result = replayRegion(region);
  if (!process.argv[2]) {
    result.confirmation = confirmRegion(region, result.summary);
    result.decisions = await decisions(region, result.summary);
  }
  if (process.argv[2]) {
    const requested = [
      ...new Set(result.summary.flatMap((r) => r.ranks.flatMap((row) => [row.mode + "/0", ...row.shortlist]))),
    ].sort();
    writeFileSync(join(process.argv[2], "finalists.json"), JSON.stringify(requested), { mode: 0o600 });
  }
  console.log(
    JSON.stringify({
      ...result,
      loadMs,
      elapsedMs: performance.now() - start,
      peakKiB: process.resourceUsage().maxRSS,
    }),
  );
}
