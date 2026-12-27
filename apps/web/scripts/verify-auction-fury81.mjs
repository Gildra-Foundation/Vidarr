// Diagnostic subset. Keep the highest confirmed item level and cheapest upgrade
// per slot, then enumerate every legal subset under one budget including rings.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { markets, input, classify, slotName, budget } from "./replay-auction-fury81.mjs";
import { receiptChecker } from "./replay-auction-receipt.mjs";
import { normalizeGearCandidate } from "../lib/wow/gearCandidates.ts";
import { variantEntity } from "../lib/wow/auctionGearDiscovery.ts";
import { auctionGearSlots } from "../lib/wow/auctionGearSelection.ts";
import { resolveEquipment, validateGearLoadout } from "../lib/wow/gearCompatibility.ts";
import { trialSlots } from "../lib/wow/auctionEquipmentTrial.ts";
import limits from "../data/wow/auction-enhancements/equipment-limits.json" with { type: "json" };

const slots = trialSlots(input.classId, input.specId);
const key = (change) => JSON.stringify(change);
function baseGear(owned) {
  const base = auctionGearSlots.map((slotType) => {
    const v = owned.gear[{ shoulder: "shoulders", wrist: "wrists" }[slotName(slotType)] ?? slotName(slotType)];
    const [cls, itemSubclassId, inventoryType, uniqueEquipped, setId, limitCategoryId] = owned.limits[v.id];
    assert.deepEqual(
      [cls, itemSubclassId, inventoryType, uniqueEquipped, setId],
      [v.item_class, v.item_subclass, v.inventory_type, v.unique_equipped, v.set_id],
    );
    assert.ok(slots(cls, itemSubclassId, inventoryType).includes(slotType));
    const limitQuantity = limits.quantities[limitCategoryId];
    assert.ok(!limitCategoryId || limitQuantity);
    return {
      slotType,
      itemId: v.id,
      itemSubclassId,
      inventoryType,
      uniqueEquipped,
      limitCategoryId,
      limitQuantity,
      level: v.ilevel,
    };
  });
  validateGearLoadout(base, input.specId);
  return base;
}

export function* combinations(choices, start = 0, selected = [], cost = 0) {
  for (let i = start; i < choices.length; i++) {
    for (const item of choices[i]) {
      const total = cost + item.price;
      if (total > budget || selected.some((other) => other.auction === item.auction)) continue;
      const next = [...selected, item];
      yield next;
      yield* combinations(choices, i + 1, next, total);
    }
  }
}

export function leaders(items) {
  if (!items.length) return [];
  const price = (a, b) => a.price - b.price || b.level - a.level || a.auction - b.auction;
  return [...new Set([items.toSorted((a, b) => b.level - a.level || price(a, b))[0], items.toSorted(price)[0]])];
}

// Every higher lot may challenge the representatives in its slot. All other
// slots retain their original two choices so we bound the number of receipts.
export function* challengers(groups) {
  const ordinary = groups.map(leaders);
  yield* combinations(ordinary);
  for (const [i, items] of groups.entries()) {
    const extra = new Set(items.filter((item) => !ordinary[i].includes(item)));
    if (!extra.size) continue;
    for (const picks of combinations(ordinary.with(i, [...extra]))) {
      if (picks.some((item) => extra.has(item))) yield picks;
    }
  }
}

function select({ realm, snapshot, market, offers, records, prices }, base, meta, levels, expanded) {
  const counts = { battlePets: market.intake.battlePets, bidOnly: market.intake.bidOnly };
  const groups = new Map(base.map((v) => [v.slotType, []]));
  const resolvedSlots = new Set();
  const classifyOne = (o) => {
    const eligible = classify(o, records);
    if (typeof eligible === "string") return eligible;
    const { change } = eligible;
    const id = key(change);
    assert.ok(meta.has(id));
    const v = meta.get(id).item;
    if (
      !v ||
      v.gildra_metadata_version !== 2 ||
      v.unknown_bonus_count ||
      !v.content_tuning_known ||
      !v.redirected_stats_known ||
      !(v.ilevel >= 1 && v.ilevel <= 1000 && v.required_level >= 0 && v.required_level <= 90)
    )
      return "unresolved";
    if (v.required_level > input.characterLevel) return "aboveLevel";
    if (v.required_profession_id) return "professionGap";
    const entity = variantEntity(records.get(o.itemId), o, v.required_level, v.ilevel);
    const candidates = eligible.slots.map((slotType) => normalizeGearCandidate(entity, { ...input, slotType }));
    if (
      candidates.some(
        (c) =>
          !c.eligible ||
          c.itemId !== v.id ||
          c.itemClassId !== v.item_class ||
          c.itemSubclassId !== v.item_subclass ||
          c.inventoryType !== v.inventory_type ||
          c.constraints.uniqueEquipped !== v.unique_equipped ||
          (c.constraints.setId ?? 0) !== v.set_id ||
          (c.constraints.limitCategoryId && !c.constraints.limitQuantity),
      )
    )
      return "metadataGap";
    for (const c of candidates) resolvedSlots.add(c.slotType);
    const higher = candidates.filter((c) => v.ilevel > base.find((b) => b.slotType === c.slotType).level);
    if (!higher.length) return "sameOrLower";
    const independent = levels.get(id);
    if (independent?.length !== 3 || !independent.every((n) => n === v.ilevel)) return "levelGap";
    if (change.modifiers.some((m) => m.type === 9 && m.value > input.characterLevel)) return "higherDrop";
    if (o.quantity !== 1) return "stackGap";
    for (const c of higher) {
      const { slotType, itemId, itemSubclassId, inventoryType } = c;
      const { uniqueEquipped, limitCategoryId, limitQuantity } = c.constraints;
      groups
        .get(slotType)
        .push({
          slotType,
          level: v.ilevel,
          change,
          price: o.buyoutCopper,
          auction: o.auctionId,
          purchase: {
            slotType,
            variantKey: eligible.key,
            itemId,
            auctionId: o.auctionId,
            lotCostCopper: o.buyoutCopper,
            quantity: o.quantity,
          },
          equip: { slotType, itemId, itemSubclassId, inventoryType, uniqueEquipped, limitCategoryId, limitQuantity },
        });
    }
    return "potential";
  };
  for (const o of offers) {
    const reason = classifyOne(o);
    counts[reason] = (counts[reason] ?? 0) + 1;
  }
  assert.equal(
    Object.values(counts).reduce((a, b) => a + b, 0),
    market.intake.total,
  );
  const check = receiptChecker(offers, prices);
  const choices = [...groups.values()].filter((v) => v.length);
  const receipts = expanded ? challengers(choices) : combinations(choices.map(leaders));
  const rows = [];
  let conflicts = 0;
  for (const picks of receipts) {
    const changes = picks.map((x) => x.equip);
    try {
      const { final, removesEquipped } = resolveEquipment(base, changes, input.specId, auctionGearSlots);
      if (removesEquipped || final.length !== 16 || changes.some((c) => !final.includes(c)))
        throw Error("unexpected hand removal");
      validateGearLoadout(final, input.specId);
    } catch (e) {
      if (e.message !== "unique_equipped_conflict") throw e;
      conflicts++;
      continue;
    }
    const cost = picks.reduce((n, x) => n + x.price, 0);
    const result = {
      purchases: picks.map((x) => x.purchase),
      totalCopper: cost,
      itemsCopper: cost,
      enhancement: { configuration: { consumables: [] } },
    };
    assert.ok(check({ result, budgetCopper: budget }).exact);
    rows.push({
      cost,
      parts: picks.map(({ slotType, change, level, auction, price }) => ({
        slot: slotName(slotType),
        change,
        level,
        auction,
        price,
      })),
    });
  }
  return { realm, snapshot, total: market.intake.total, counts, slots: resolvedSlots.size, conflicts, rows };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const read = (name) => readFileSync(join(process.argv[2], name), "utf8");
  const base = baseGear(JSON.parse(read("owned.json")));
  const meta = new Map(
    read("metadata.jsonl")
      .trim()
      .split("\n")
      .map((line) => {
        const r = JSON.parse(line);
        return [key(r.change), r];
      }),
  );
  const levels = new Map(JSON.parse(read("levels.json")).map((r) => [key(r.change), r.levels]));
  const expanded = process.argv[3] === "--challengers";
  assert.ok(process.argv.length === (expanded ? 4 : 3), "unexpected verification mode");
  for (const market of markets()) console.log(JSON.stringify(select(market, base, meta, levels, expanded)));
}
