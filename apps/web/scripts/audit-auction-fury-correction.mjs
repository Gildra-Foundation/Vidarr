// M69. Replay the exact M68 receipts after the type-51 correction. Rust supplies
// stat vectors, never the expected levels or eligibility of the purchases.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { createReadStream, readFileSync } from "node:fs";
import { createInterface } from "node:readline";
import { pathToFileURL } from "node:url";
import { validAuctionWeapon } from "../lib/wow/auctionItemVariant.ts";
import { createExactCommodityPriceCache } from "../lib/wow/auctionGearCost.ts";
import { budgetCopper, enhancementOptions, furyReceiptChecker, replay } from "./replay-auction-fury-receipts.mjs";

export async function readAnswers(path) {
  const answers = new Map();
  for await (const line of createInterface({ input: createReadStream(path), crlfDelay: Infinity })) {
    if (!line.startsWith("72 ")) continue;
    const [, name, key, ...fields] = line.split(" ");
    const id = name + "/" + key;
    assert.ok(!answers.has(id), "duplicate Rust variant");
    answers.set(id, fields);
  }
  return answers;
}

// Only the [342,571] segment of Midnight curve 92181 occurs among these lots.
// Do not extrapolate to other configurations, eras or already squished data.
export function correctedVariant(v, fields) {
  assert.equal(fields?.[0], "stats", "missing Rust allocation");
  const e = v.enhancements;
  const [itemLevel, ...facts] = fields.slice(1, 8).map(Number);
  assert.deepEqual(facts, [
    v.requiredLevel,
    v.quality,
    v.itemClassId,
    v.itemSubclassId,
    v.inventoryType,
    e.socketBonusId,
  ]);
  const appliedStatsV1 = fields.slice(8, 54).map(Number);
  assert.equal(appliedStatsV1.length, 46);
  assert.ok(appliedStatsV1.every(Number.isFinite));
  const k = v.itemClassId === 2 ? 59 : 54;
  assert.equal(fields[k], "gear");
  assert.deepEqual(fields.slice(k + 1, k + 9).map(Number), [
    +v.uniqueEquipped,
    v.setId,
    e.requiredProfessionId,
    e.requiredProfessionRank,
    ...e.socketColors,
    e.socketCount,
  ]);
  const changed = v.change.bonusIds.includes(10382);
  if (changed) {
    assert.ok(v.change.modifiers.some((m) => m.type === 9 && m.value > 0));
    assert.ok(v.itemLevel >= 342 && v.itemLevel <= 571, "unverified curve segment");
    assert.equal(itemLevel, Math.round(70 + ((v.itemLevel - 342) * 10) / (571 - 342)), "wrong squish");
    assert.notDeepEqual(appliedStatsV1, v.appliedStatsV1, "stale stats");
  } else {
    assert.equal(itemLevel, v.itemLevel, "unexpected level drift");
    assert.deepEqual(appliedStatsV1, v.appliedStatsV1);
  }
  let weapon;
  if (v.itemClassId === 2) {
    const [minDamage, maxDamage, speedSeconds, dps, combatDps] = fields.slice(54, 59).map(Number);
    weapon = { minDamage, maxDamage, speedSeconds, dps, combatDps };
    assert.ok(validAuctionWeapon(weapon), "invalid Rust weapon");
    assert.ok(combatDps > 0 && Number.isFinite(combatDps));
    assert.equal(dps, (minDamage + maxDamage) / (2 * speedSeconds));
    // M49 omitted a zero tooltip range. At level one the unrounded
    // combat budget can be positive while both displayed damages round to zero.
    if (!v.weapon) assert.ok(itemLevel === 1 && maxDamage === 0, "missing native weapon");
    else if (changed) {
      assert.equal(speedSeconds, v.weapon.speedSeconds);
      assert.ok(dps < v.weapon.dps, "stale weapon damage");
    } else assert.deepEqual({ minDamage, maxDamage, speedSeconds, dps }, v.weapon);
  }
  // Old named tooltip stats must never travel with a corrected level.
  return { ...v, itemLevel, appliedStatsV1, weapon, stats: undefined };
}

export function enchantStatus(v, q, quotes) {
  const { enchantChoices, coverageGaps = [] } = enhancementOptions(v);
  const choices = enchantChoices.filter((c) => !c.category && !c.uniqueEquipped);
  if (choices.some((c) => c.simulationId === q.simulationId && c.consumableItemId === q.itemId)) return;
  const alternatives = [];
  for (const { simulationId, consumableItemId } of choices) {
    const price = quotes.cost(consumableItemId, 1);
    if (price !== null && q.hostPrice + price <= budgetCopper)
      alternatives.push({ simulationId, itemId: consumableItemId, cost: q.hostPrice + price });
  }
  return { coverageGaps, alternatives };
}

// Keep the M66 purchase format, but no inherited DPS, seed or ranking. Many
// rejected scrolls lead to the same replacement on one physical weapon.
export function addAlternatives(out, original, host, alternatives, oldChoices, check) {
  const { realm, parts, consumable } = original;
  for (const { simulationId, itemId, cost } of alternatives) {
    if (oldChoices.some((c) => c.simulationId === simulationId && c.consumableItemId === itemId)) continue;
    const commands = [host.commands[0] + ",enchant_id=" + simulationId];
    const row = {
      realm,
      kind: "enchant",
      commands,
      parts,
      cost,
      consumable: { ...consumable, simulationId, itemId, price: cost - host.cost },
    };
    const key = JSON.stringify([realm, commands]);
    if (out.has(key)) {
      assert.deepEqual(out.get(key), row, "conflicting replacement receipts");
      continue;
    }
    assert.equal(check(row).cost, cost);
    out.set(key, row);
  }
}

export function inspectMarket({ snapshot, market, prices, records, native }, answers, replacements) {
  const current = new Map();
  const check = furyReceiptChecker(market, prices, records, current);
  const quotes = createExactCommodityPriceCache(prices);
  return (row, old) => {
    const changed = [];
    for (const [, key] of row.parts) {
      const v = native.get(key);
      if (!current.has(key)) current.set(key, correctedVariant(v, answers.get(snapshot + ".fury-warrior/" + key)));
      if (current.get(key).itemLevel !== v.itemLevel) changed.push(key);
    }
    const q = row.consumable;
    const rejected = row.kind === "enchant" && enchantStatus(current.get(q.key), q, quotes);
    let purchase = row;
    if (rejected) {
      assert.ok(changed.includes(q.key), "unrelated enchant drift");
      // The original charge is still in the raw snapshot. Check the bare host
      // separately and never turn it into a valid receipt for the old enchant.
      const cmd = row.commands[0].replace(/,enchant_id=\d+$/, "");
      purchase = { ...row, commands: [cmd], kind: "single", cost: q.hostPrice, consumable: undefined };
      if (replacements) {
        const oldChoices = enhancementOptions(native.get(q.key)).enchantChoices;
        addAlternatives(replacements, row, purchase, rejected.alternatives, oldChoices, check);
      }
    }
    const checked = check(purchase);
    assert.deepEqual([checked.lost, checked.gained], [old.lost, old.gained]);
    return {
      ...old,
      previousLevels: old.levels,
      previousCost: old.cost,
      levels: checked.levels,
      aboveControl: checked.aboveControl,
      cost: rejected ? null : checked.cost,
      changed,
      status: rejected ? "reject_enchant" : changed.length ? "rerun" : "unchanged",
      ...(rejected && { hostCost: checked.cost, ...rejected }),
      ...(changed.length && { commands: purchase.commands }),
    };
  };
}

export function verifyRechecks(rows, simulations) {
  const checks = new Map(simulations.map((s) => [JSON.stringify(s.cmd), s]));
  assert.equal(checks.size, simulations.length, "duplicate recheck");
  const base = checks.get("[]");
  assert.ok(base?.dps > 0 && base.n === 2000 && base.seed === 191009, "missing M69 equipped control");
  const used = new Set(["[]"]);
  for (const row of rows) {
    if (!row.changed.length) continue;
    const key = JSON.stringify(row.commands);
    const result = checks.get(key);
    assert.ok(result && result.n === base.n && result.seed === base.seed && result.dps > 0, "missing M69 recheck");
    assert.deepEqual(result.levels, row.levels, "Rust and SimC item levels differ");
    used.add(key);
    if (row.status === "rerun") row.status = "rechecked";
  }
  assert.equal(used.size, checks.size, "unmatched recheck");
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const args = process.argv.slice(2);
  const replacements = args.at(-1) === "--alternatives" ? new Map() : null;
  if (replacements) args.pop();
  const [pages, folder, rust, rechecks] = args;
  assert.ok(
    pages && folder && rust && args.length <= 4,
    "expected M49 catalog, M66 receipts, M69 answers.txt [recheck.jsonl] [--alternatives]",
  );
  const answers = await readAnswers(rust);
  const digest = createHash("sha256");
  const rows = replay(pages, folder, (context) => {
    const inspect = inspectMarket(context, answers, replacements);
    return (row, old) => {
      digest.update(JSON.stringify(old) + "\n");
      return inspect(row, old);
    };
  });
  assert.equal(digest.digest("hex"), "f1fff2bcedb7fec3707748910fd1f5f18295285a4f7dc5d3d4af6c8d8191eee0", "M68 drift");
  if (rechecks)
    verifyRechecks(
      rows,
      readFileSync(rechecks, "utf8")
        .trim()
        .split("\n")
        .map((line) => JSON.parse(line)),
    );
  for (const row of replacements ? replacements.values() : rows) console.log(JSON.stringify(row));
}
