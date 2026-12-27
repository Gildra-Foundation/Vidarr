import assert from "node:assert/strict";
import { test } from "node:test";
import {
  addAlternatives,
  correctedVariant,
  enchantStatus,
  verifyRechecks,
} from "../../../scripts/audit-auction-fury-correction.mjs";
import { createExactCommodityPriceCache } from "../../../lib/wow/auctionGearCost.ts";

function weapon() {
  const values = [0, 9, 13, ...Array(43).fill(0)];
  const v = {
    itemId: 224631,
    engine: "SimulationCraft 1210-01 · 18428cd",
    itemLevel: 532,
    requiredLevel: 70,
    quality: 2,
    itemClassId: 2,
    itemSubclassId: 4,
    inventoryType: 13,
    uniqueEquipped: false,
    setId: 0,
    nativeNoItemEffects: true,
    enhancements: {
      socketBonusId: 0,
      socketCount: 0,
      socketColors: [0, 0, 0],
      requiredProfessionId: 0,
      requiredProfessionRank: 0,
    },
    change: { bonusIds: [1682, 6652, 10382, 10844], modifiers: [{ type: 9, value: 77 }] },
    weapon: { minDamage: 1542, maxDamage: 1983, speedSeconds: 2.6, dps: 3525 / 5.2 },
    stats: { agility: 597, stamina: 14714 },
    appliedStatsV1: [0, 597, 14714, ...Array(43).fill(0)],
  };
  const fields = [
    "stats",
    78,
    70,
    2,
    2,
    4,
    13,
    0,
    ...values,
    22,
    29,
    2.6,
    51 / 5.2,
    9.86658,
    "gear",
    0,
    0,
    0,
    0,
    0,
    0,
    0,
    0,
  ].map(String);
  return { v, fields };
}

test("correct both stats and weapon damage and reject stale inputs", () => {
  const { v, fields } = weapon();
  const next = correctedVariant(v, fields);
  assert.equal(next.itemLevel, 78);
  assert.equal(next.appliedStatsV1[1], 9);
  assert.equal(next.stats, undefined);
  assert.equal(next.weapon.combatDps, 9.86658);
  assert.equal(v.itemLevel, 532);
  assert.throws(() => correctedVariant(v, fields.with(1, "532")), /wrong squish/);
  assert.throws(() => correctedVariant({ ...v, appliedStatsV1: next.appliedStatsV1 }, fields), /stale stats/);
  assert.throws(() => correctedVariant({ ...v, weapon: next.weapon }, fields), /stale weapon/);
  assert.throws(() => correctedVariant(v, ["fallback"]), /missing Rust/);
  assert.throws(() => correctedVariant(v, fields.with(2, "50")));
  assert.throws(() => correctedVariant(v, fields.with(-1, "1")));
});

test("reject unrelated level drift and unknown curve segments", () => {
  const { v, fields } = weapon();
  assert.throws(() => correctedVariant({ ...v, itemLevel: 78 }, fields), /unverified curve segment/);
  v.change.bonusIds = [103820];
  assert.throws(() => correctedVariant(v, fields), /unexpected level drift/);
});

test("require exact enchant eligibility, available stock and room for both item and scroll", () => {
  const { v, fields } = weapon();
  const q = { simulationId: 8689, itemId: 273072, hostPrice: 12499900 };
  const quotes = createExactCommodityPriceCache({ 38779: { ladder: [[100, 1]] }, 38780: { ladder: [[101, 2]] } });
  assert.equal(enchantStatus(v, q, quotes), undefined);
  const target = correctedVariant(v, fields);
  assert.deepEqual(enchantStatus(target, q, quotes), {
    coverageGaps: [],
    alternatives: [{ simulationId: 249, itemId: 38779, cost: 12500000 }],
  });
  const helm = { ...target, itemId: 224616, itemLevel: 79, itemClassId: 4, inventoryType: 1 };
  assert.deepEqual(enchantStatus(helm, q, quotes), { coverageGaps: ["no_supported_enchant"], alternatives: [] });
});

test("recheck commands and levels together and never approve rejected enchants on bare hosts", () => {
  const row = { changed: ["mh"], status: "rerun", commands: ["main_hand=...", "feet=..."], levels: [78, 250] };
  const bare = { changed: ["mh"], status: "reject_enchant", commands: ["main_hand=..."], levels: [78] };
  const base = { cmd: [], levels: [], dps: 240100, n: 2000, seed: 191009 };
  const result = { ...base, cmd: row.commands, levels: row.levels };
  assert.throws(() => verifyRechecks([row], [base, { ...result, levels: [532, 250] }]), /levels differ/);
  assert.throws(() => verifyRechecks([row], [base, { ...result, seed: 1 }]), /missing M69/);
  assert.throws(() => verifyRechecks([row], [base, result, result]), /duplicate/);
  verifyRechecks([row, bare], [base, result, { ...base, cmd: bare.commands, levels: bare.levels }]);
  assert.equal(row.status, "rechecked");
  assert.equal(bare.status, "reject_enchant");
});

test("export only newly eligible, fully revalidated commands and reject conflicting charges", () => {
  const out = new Map();
  const original = {
    realm: 127,
    parts: [["MAIN_HAND", "key", 100, 300, 224636]],
    ratio: 1.1,
    consumable: { slot: "MAIN_HAND", simulationId: 8689, itemId: 273072, price: 600, hostPrice: 300 },
  };
  const host = { commands: ["main_hand=...,id=224636"], cost: 300 };
  const previous = [{ simulationId: 250, consumableItemId: 38780 }];
  const next = { simulationId: 249, itemId: 38779, cost: 400 };
  const quoted = [next, { simulationId: 250, itemId: 38780, cost: 600 }];
  let checks = 0;
  const check = (row) => {
    checks++;
    assert.equal(row.ratio, undefined);
    assert.deepEqual(row.parts, original.parts);
    assert.deepEqual(row.commands, ["main_hand=...,id=224636,enchant_id=249"]);
    assert.equal(row.consumable.itemId, 38779);
    assert.equal(row.consumable.price, 100);
    return { cost: row.cost };
  };
  addAlternatives(out, original, host, quoted, previous, check);
  addAlternatives(out, original, host, quoted, previous, check);
  assert.equal(out.size, 1);
  assert.equal(checks, 1);
  assert.throws(() => addAlternatives(out, original, host, [{ ...next, cost: 401 }], previous, check), /conflicting/);
  assert.throws(
    () =>
      addAlternatives(new Map(), original, host, quoted, previous, () => {
        throw Error("stale price");
      }),
    /stale price/,
  );
});

test("only recover omitted weapon damage for verified level-one rounded zero ranges", () => {
  const { v, fields } = weapon();
  const next = { ...v, change: { bonusIds: [] }, itemLevel: 1, weapon: undefined };
  fields[1] = "1";
  fields.splice(8, 46, ...v.appliedStatsV1.map(String));
  fields.splice(54, 5, "0", "0", "1.8", "0", "0.20182");
  assert.equal(correctedVariant(next, fields).weapon.dps, 0);
  assert.throws(() => correctedVariant(next, fields.with(58, "1")), /invalid Rust weapon/);
  assert.throws(() => correctedVariant({ ...next, itemLevel: 2 }, fields.with(1, "2")), /missing native weapon/);
});
