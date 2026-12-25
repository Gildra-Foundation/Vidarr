import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { archive, readMarket } from "./replay-auction-region.mjs";
import { upgradePlan } from "./replay-auction-ring-upgrades.mjs";
import { loadScores, trial } from "./replay-auction-upgrade-combat.mjs";
import { receiptChecker } from "./replay-auction-receipt.mjs";
import { auctionGearPurchase } from "../lib/wow/auctionGearPlanner.ts";
import { verifyMarketCandidates } from "../lib/wow/auctionGearMarketFinal.ts";

const engine = "SimulationCraft 1210-01 · 18428cd";
// The frozen fixture is replayed with a local clock so production freshness
// checks remain enabled. This adapter cannot issue any live market requests.
export async function replayFinalists(region, plan, dir = archive) {
  const { ranking } = trial(plan, dir);
  const full = loadScores(dir, plan.input, "full");
  const confirm = loadScores(dir, plan.input, "confirm", ranking.keys);
  const decisions = [];
  for (const { realm, offers } of plan.markets) {
    const market = region.realms.get(realm);
    const check = receiptChecker(market.offers, region.prices);
    const options = offers.flatMap((o) =>
      ["FINGER_1", "FINGER_2"].map((slotType) => ({
        ...o,
        id: [o.auctionId, slotType, o.variantKey].join(":"),
        candidate: { ...o.candidate, slotType },
      })),
    );
    const byId = new Map(options.map((o) => [o.id, o]));
    const budgetCopper = 1000000,
      profile = plan.input.sha256;
    const group = ranking.results.find((r) => r.realm === realm);
    for (const method of ["production", "group", "all"]) {
      const rows = group[method].map((r) => ({
        ...r,
        simulation: { ...r.scores[0], iterations: 100, confidence: 95, engine },
        purchases: r.optionIds.map((id) => auctionGearPurchase(byId.get(id))),
      }));
      const calls = { finalist: [], confirm: [] };
      const now = new Date().toISOString();
      const context = {
        profileFingerprint: profile,
        market: { id: realm, sourceUpdatedAt: now },
        specId: plan.input.spec,
        currentBySlot: new Map(),
        loadout: [],
        character: { region: "eu", level: 90 },
        input: { budgetCopper, objective: "dps" },
        async simulate(picks, signal, owned, mode) {
          signal.throwIfAborted();
          assert.equal(owned?.length ?? 0, 0);
          const key = ["FINGER_1", "FINGER_2"]
            .map((slot) => {
              const o = picks.find((x) => x.candidate.slotType === slot);
              return o
                ? [o.variantKey, o.customization.gemIds?.[0] ?? 0, o.customization.enchantId ?? 0].join("/")
                : "";
            })
            .join("+");
          calls[mode].push(key);
          const score = (mode === "confirm" ? confirm : full).get(key);
          assert.ok(score, key);
          return { ...score, engine, confidence: 95, iterations: mode === "confirm" ? 2000 : 750 };
        },
      };
      const screened = {
        candidates: { market: realm, profile, validUntil: 0, stage: { recommendations: rows, reasons: [] } },
        reasons: new Set(),
      };
      const verify = async (prices) =>
        verifyMarketCandidates(context, options, screened, new AbortController().signal, async () => ({
          prices,
          fetchedAt: now,
          sourceUpdatedAt: now,
        }));
      const decision = await verify(region.prices);
      assert.deepEqual(calls.finalist.slice().sort(), ["+", ...rows.map((r) => r.key)].sort());
      assert.ok(calls.confirm.length <= 6);
      const visible = [...decision.recommendations, ...(decision.comparablePurchases ?? [])];
      for (const r of visible) {
        const { itemsCopper, totalCopper } = r.configuration;
        assert.ok(
          check({ budgetCopper, result: { itemsCopper, totalCopper, purchases: r.purchases, enhancement: r } })
            .exact,
        );
      }
      decisions.push({
        realm,
        method,
        checked: calls.finalist.length,
        confirmed: calls.confirm.length,
        reasons: decision.reasons,
        recommended: decision.recommendations.length,
        alternatives: decision.comparablePurchases?.length ?? 0,
      });
      if (visible.some((r) => r.configuration.consumables.length)) {
        const unavailable = await verify({});
        assert.ok(unavailable.reasons.includes("purchase_quote_changed"));
        assert.equal(unavailable.recommendations.length, 0);
        assert.ok(!unavailable.comparablePurchases?.length);
      }
    }
  }
  return decisions;
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const region = readMarket();
  for (const spec of [251, 72]) console.log(spec, await replayFinalists(region, upgradePlan(region, spec)));
}
