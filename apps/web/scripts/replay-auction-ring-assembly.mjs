import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { assembleAuctionGear } from "../lib/wow/auctionGearPlanner.ts";
import { readMarket } from "./replay-auction-region.mjs";
import { ringPlan } from "./replay-auction-rings.mjs";
import { measurements } from "./replay-auction-ring-combat.mjs";
import { receiptChecker } from "./replay-auction-receipt.mjs";

const slots = ["FINGER_1", "FINGER_2"];
function identity(selected, empty) {
  return slots
    .map(
      (slot) =>
        selected.find((o) => (o.candidate?.slotType ?? o.slotType) === slot)?.variantKey ?? (empty ? "empty" : ""),
    )
    .join("+");
}
export async function assembleRings(region, plan, full, pageSize = 2000, reuse = false) {
  const output = [];
  const now = Date.now;
  try {
    for (const { realm, gold, offers, rows } of plan.markets) {
      const market = region.realms.get(realm),
        budgetCopper = gold * 10000;
      Date.now = () => Date.parse(market.fetchedAt);
      const check = receiptChecker(market.offers, region.prices);
      const options = offers.flatMap((o) =>
        slots.map((slotType) => ({
          ...o,
          id: [o.auctionId, slotType, o.variantKey].join(":"),
          candidate: { ...o.candidate, slotType },
        })),
      );
      for (const empty of [false, true]) {
        const control = identity([], empty);
        const scores = (selected) => {
          const key = identity(selected, empty),
            score = full.get(key);
          assert.ok(score, key);
          return { ...score, confidence: 95, engine: "SimulationCraft 1210-01 · 18428cd", iterations: 750 };
        };
        const measured = new Set();
        const simulate = async (selected) => {
          measured.add(identity(selected, empty));
          return scores(selected);
        };
        let checkpoint,
          result,
          turns = 0;
        do {
          assert.ok(++turns <= 500);
          ({ result, checkpoint } = await assembleAuctionGear({
            searchId: "mid2-" + realm + "-" + control,
            market,
            options,
            objective: "dps",
            specId: 72,
            selectedSlots: slots,
            budgetCopper,
            loadout: empty ? [] : plan.input.worn,
            signal: new AbortController().signal,
            maxNewSimulations: pageSize,
            checkpoint,
            simulate,
            ...(reuse
              ? {
                  baseline: scores([]),
                  bareEquipmentProofs: true,
                  groupCraftedEquipment: true,
                  reuseAppliedStats: true,
                }
              : { recheckEquipment: simulate, preciseSingleCards: true }),
          }));
          if (!result.exhaustiveComplete) checkpoint = JSON.parse(JSON.stringify(checkpoint));
        } while (!result.exhaustiveComplete);
        const choices = [
          { key: control, cost: 0 },
          ...rows.map((r) => ({ key: empty ? r.keys.map((k) => k || "empty").join("+") : r.key, cost: r.cost })),
        ];
        const [best] = choices.sort((a, b) => full.get(b.key).dps - full.get(a.key).dps || a.cost - b.cost);
        const picked = identity(result.purchases, empty);
        assert.deepEqual(picked.split("+").sort(), best.key.split("+").sort());
        assert.equal(full.get(picked).dps, full.get(best.key).dps);
        assert.equal(result.spentCopper, best.cost);
        assert.equal(result.comparison.candidateDps, full.get(best.key).dps);
        assert.equal(result.comparison.baselineDps, full.get(control).dps);
        if (result.purchases.length)
          assert.ok(
            check({
              budgetCopper,
              result: {
                purchases: result.purchases,
                itemsCopper: result.spentCopper,
                totalCopper: result.spentCopper,
              },
            }).exact,
          );
        output.push({
          realm,
          control,
          turns,
          measured: measured.size,
          total: choices.length,
          picked,
          cost: result.spentCopper,
          exact: picked === best.key,
        });
      }
    }
  } finally {
    Date.now = now;
  }
  return output;
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const start = performance.now();
  const region = readMarket(),
    dir = process.env.GILDRA_REGION_REPLAY;
  const plan = ringPlan(region, dir);
  const full = measurements(dir, plan, "full");
  console.log({ prepareMs: performance.now() - start });
  for (const reuse of [false, true]) {
    const before = performance.now();
    const results = await assembleRings(region, plan, full, 12, reuse);
    console.log({ reuse, ms: performance.now() - before, nodePeakKiB: process.resourceUsage().maxRSS });
    console.table(results);
  }
}
