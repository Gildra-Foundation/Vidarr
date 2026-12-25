import assert from "node:assert/strict";
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { ringPurchaseIdentity } from "../lib/wow/auctionGearRingMirrors.ts";
import { marketDpsShortlist } from "../lib/wow/auctionGearMarketFinal.ts";
import { archive, readMarket } from "./replay-auction-region.mjs";
import { ringPlan } from "./replay-auction-rings.mjs";
import { measurements, screenRings, rankRings, compareRings } from "./replay-auction-ring-combat.mjs";

const slots = ["FINGER_1", "FINGER_2"];
const engine = "SimulationCraft 1210-01 · 18428cd";
export function distinctRings(plan, screen, full) {
  const scenarios = screenRings(plan, screen);
  const keys = new Set(["+", "empty+empty"]);
  const results = scenarios.map(({ realm, gold, control, rows, prefixes }) => {
    const { offers } = plan.markets.find((m) => m.realm === realm);
    const options = new Map(
      offers.flatMap((o) =>
        slots.map((slotType) => {
          const id = [o.auctionId, slotType, o.variantKey].join(":");
          return [id, { ...o, id, candidate: { ...o.candidate, slotType } }];
        }),
      ),
    );
    const identify = ringPurchaseIdentity(options, engine, 72, control !== "+");
    const entries = rows.map((r) => {
      let index = 0;
      const edits = r.keys.flatMap((variantKey, i) =>
        variantKey ? [{ slotType: slots[i], variantKey, enchantId: 0, gemIds: [] }] : [],
      );
      const optionIds = edits.map((e) => [r.auctions[index++], e.slotType, e.variantKey].join(":"));
      assert.ok(optionIds.every((k) => options.has(k)));
      return { ...r, optionIds, configuration: { ...r.configuration, slots: edits, consumables: [] } };
    });
    function top(list, data) {
      const shortlist = marketDpsShortlist(identify);
      for (const r of list) {
        const simulation = { ...data.get(r.key), engine };
        shortlist.offer(r.configuration, () => ({ ...r, simulation }), simulation);
      }
      return shortlist.best;
    }
    let direct = 0,
      guarded = 0,
      last;
    for (const { cost, band } of prefixes) {
      const allowed = entries.filter((r) => r.cost <= cost);
      const short = top(allowed, screen);
      const group = top(
        allowed.filter((r) => band.includes(r.key)),
        full,
      );
      const all = top(allowed, full);
      if (short.some((r) => r.key === all[0].key)) direct++;
      if (group[0].key === all[0].key) guarded++;
      last = { short, group, all };
    }
    for (const r of Object.values(last).flat()) keys.add(r.key);
    return { realm, gold, control, direct, guarded, thresholds: prefixes.length, ...last };
  });
  return { results, keys: [...keys].sort() };
}
export function distinctTrial(plan, dir) {
  const screen = measurements(dir, plan, "screen"),
    full = measurements(dir, plan, "full");
  const old = rankRings(screenRings(plan, screen), full);
  const confirmed = measurements(dir, plan, "confirm", old.keys);
  const ranking = distinctRings(plan, screen, full);
  const missing = ranking.keys.filter((k) => !confirmed.has(k));
  return { ranking, confirmed, missing };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const dir = join(archive, "rings"),
    out = process.env.GILDRA_REGION_REPLAY;
  const plan = ringPlan(readMarket(), dir);
  const { ranking, confirmed, missing } = distinctTrial(plan, dir);
  console.log({ keys: ranking.keys.length, missing: missing.length });
  if (process.argv[2] === "prepare") writeFileSync(join(out, "confirm.keys.json"), JSON.stringify(missing));
  else {
    for (const [k, v] of measurements(out, plan, "confirm", missing)) confirmed.set(k, v);
    console.log(JSON.stringify(compareRings(ranking, confirmed)));
  }
}
