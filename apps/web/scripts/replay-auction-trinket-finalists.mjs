import assert from "node:assert/strict";
import { auctionGearPurchase } from "../lib/wow/auctionGearPlanner.ts";
import { trinketFinalistIdentity } from "../lib/wow/auctionTrinketPurchase.ts";
import { marketDpsShortlist, verifyMarketCandidates } from "../lib/wow/auctionGearMarketFinal.ts";
import { receiptChecker } from "./replay-auction-receipt.mjs";

const engine = "SimulationCraft 1210-01 · 18428cd",
  slots = ["TRINKET_1", "TRINKET_2"];
export function distinctFinalists(plan, scenarios, scores, guarded, iterations = 750, visit) {
  const keys = new Set();
  const results = scenarios.map(({ realm, control, rows, prefixes }) => {
    const offers = plan.markets.find((m) => m.realm === realm).offers;
    const options = offers.flatMap((o) =>
      slots.map((slotType) => ({
        ...o,
        id: [o.auctionId, slotType, o.variantKey].join(":"),
        candidate: { ...o.candidate, slotType },
      })),
    );
    const byId = new Map(options.map((o) => [o.id, o]));
    const identity = trinketFinalistIdentity(byId, engine);
    const shortlist = marketDpsShortlist(identity);
    const band = new Set(prefixes.at(-1)?.band);
    for (const [index, row] of rows.entries()) {
      if (guarded && !band.has(row.key)) continue;
      const simulation = { engine, ...scores.get(row.key), iterations, confidence: 95 };
      assert.ok(simulation.dps > 0);
      shortlist.offer(
        row.configuration,
        () => {
          let i = 0;
          const picks = row.keys.flatMap((k, j) =>
            k ? [byId.get([row.auctions[i++], slots[j], k].join(":"))] : [],
          );
          const result = {
            optionIds: picks.map((o) => o.id),
            purchases: picks.map(auctionGearPurchase),
            simulation,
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
          if (simulation.simcModelWarningV1) assert.equal(identity(result), undefined);
          else assert.ok(identity(result));
          return result;
        },
        simulation,
      );
      if (visit && row.cost !== rows[index + 1]?.cost)
        visit(
          realm,
          control,
          row.cost,
          shortlist.best.map((r) => r.configuration.key),
        );
    }
    const best = shortlist.best;
    assert.ok(best.length || !rows.length);
    keys.add(control);
    for (const r of best) keys.add(r.configuration.key);
    return { realm, control, options, best };
  });
  return { keys: [...keys].sort(), results };
}

// Exercise production significance, repricing and physical receipt checks
// using only the captured prices and measurements for each selected gear.
export async function replayTrinketDecision(region, plan, { realm, control, options, best }, checked, confirmed) {
  const now = new Date().toISOString(),
    profile = plan.input.profile;
  const market = region.realms.get(realm);
  const budgetCopper = plan.markets.find((m) => m.realm === realm).gold * 10000;
  const context = {
    profileFingerprint: profile,
    market: { id: market.id, sourceUpdatedAt: now },
    specId: plan.input.spec,
    currentBySlot: new Map(),
    character: { region: market.region, level: 90 },
    input: { budgetCopper, objective: "dps" },
    async simulate(picks, signal, owned, mode) {
      const key = slots
        .map((slot, i) => picks.find((o) => o.candidate.slotType === slot)?.variantKey ?? control.split("+")[i])
        .join("+");
      const score = (mode === "confirm" ? confirmed : checked).get(key);
      assert.ok(score, key);
      return { ...score, engine, confidence: 95, iterations: mode === "confirm" ? 2000 : 750 };
    },
  };
  const screened = {
    candidates: {
      market: market.id,
      profile,
      validUntil: 0,
      stage: { recommendations: structuredClone(best), reasons: [] },
    },
    reasons: new Set(),
  };
  const decision = await verifyMarketCandidates(
    context,
    options,
    screened,
    new AbortController().signal,
    async () => ({ prices: {}, fetchedAt: now, sourceUpdatedAt: now }),
  );
  const check = receiptChecker(market.offers, region.prices);
  for (const winner of [...decision.recommendations, ...(decision.comparablePurchases ?? [])]) {
    const { itemsCopper, totalCopper } = winner.configuration;
    assert.ok(
      check({
        budgetCopper,
        result: { itemsCopper, totalCopper, purchases: winner.purchases, enhancement: winner },
      }).exact,
    );
  }
  return decision;
}

// Compare both the numeric optimum and the user-facing decision. A
// statistically unresolved comparison must never count as a recommendation.
export async function compareTrinketDecisions(region, plan, trial, confirmed) {
  const decisions = [];
  for (const [i, s] of trial.selected.results.entries()) {
    const ref = trial.oracle.results[i];
    assert.equal(s.control, ref.control);
    assert.equal(s.realm, ref.realm);
    assert.equal(ref.best[0]?.configuration.key, trial.ranking.results[i].all[0]?.key);
    const describe = async (group, scores) => {
      const { control, best } = group;
      const choices = [{ key: control, totalCopper: 0 }, ...best.map((r) => r.configuration)];
      choices.sort(
        (a, b) =>
          confirmed.get(b.key).dps - confirmed.get(a.key).dps ||
          a.totalCopper - b.totalCopper ||
          a.key.localeCompare(b.key),
      );
      const top = choices[0],
        base = confirmed.get(control).dps,
        dps = confirmed.get(top.key).dps;
      const decision = await replayTrinketDecision(region, plan, group, scores, confirmed);
      const winner = decision.recommendations[0];
      if (winner) assert.ok(best.some((r) => r.configuration.key === winner.configuration.key));
      return {
        key: top.key,
        price: top.totalCopper,
        base,
        dps,
        gain: 100 * (dps / base - 1),
        buy: winner?.purchases.map((p) => p.auctionId).sort((a, b) => a - b) ?? [],
        reasons: decision.reasons,
        alternatives: (decision.comparablePurchases ?? []).map((r) => r.configuration.key).sort(),
      };
    };
    const actual = await describe(s, trial.checked),
      expected = await describe(ref, trial.full);
    decisions.push({
      realm: s.realm,
      control: s.control === "+" ? "MID2" : "low",
      finalists: s.best.length,
      hit: ref.best.length ? s.best.some((r) => r.configuration.key === ref.best[0].configuration.key) : null,
      sameWinner: actual.key === expected.key,
      samePurchase: JSON.stringify(actual.buy) === JSON.stringify(expected.buy),
      sameStatus: JSON.stringify(actual.reasons) === JSON.stringify(expected.reasons),
      sameAlternatives: JSON.stringify(actual.alternatives) === JSON.stringify(expected.alternatives),
      actual,
      expected,
    });
  }
  return decisions;
}
