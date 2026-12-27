// M103. Only the stat-only catalog is shared between incoming variants.
// Never merge physical lots, variant keys, or the commands used for combat.
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { hostChoices, resolveHost } from "./incoming-auction-fury90.mjs";
import { budget, slotName } from "./replay-auction-fury81.mjs";
import { choices, region, verify } from "./replay-auction-fury90-gems.mjs";
import { load } from "./select-auction-fury90.mjs";
import { receiptChecker } from "./replay-auction-receipt.mjs";
import { checker } from "./verify-auction-fury90.mjs";
import { command, equippedGear, receiptLines, retainedCommand } from "./verify-auction-fury90-gems.mjs";

const jewelry = ["NECK", "FINGER_1", "FINGER_2"];

function metadata(folder) {
  const raw = readFileSync(join(folder,"market/metadata.jsonl"));
  assert.ok([
    "43954507740a7f20eef7ed1747564b6a114447bdde550c5598f667ebf9bcb831",
    "892d2fa9bb42e7fa23f6ed556658b2022d8a1f663793eab213dbf18d908eddc8",
  ].includes(hash("sha256",raw)), "unknown item metadata");
  const items = new Map();
  for (const line of raw.toString().trim().split("\n")) {
    const { change, item } = JSON.parse(line);
    if (!["neck","finger1","finger2"].includes(change.slot)) continue;
    const key = JSON.stringify(change);
    assert.ok(!items.has(key));
    items.set(key, item);
  }
  return items;
}

function itemFor(items, candidate) {
  const p = items.get(JSON.stringify(candidate.change));
  assert.equal(p.id, candidate.change.itemId);
  assert.equal(p.ilevel, candidate.level);
  return p;
}

export function catalog(items, sources) {
  const markets = [], groups = [], indices = new Map(), quoted = new WeakMap();
  for (const { source, row } of sources) {
    const { snapshot, realm, candidates } = row, { prices } = source;
    const hosts = [], gaps = [];
    if (!quoted.has(prices)) quoted.set(prices, new Map());
    const cache = quoted.get(prices);
    for (const c of candidates) for (const slot of c.slots) {
      if (!jewelry.includes(slot)) continue;
      const options = hostChoices(slot, itemFor(items, c));
      if (options.gap) {
        gaps.push([slot,c.key,options.gap]);
        continue;
      }
      // Exact target rules first. Quote identical permission sets only once
      // per immutable regional ladder, even when many realms share it.
      const { gem, enchant } = options[slotName(slot)];
      const tag = JSON.stringify([slot,gem.map(g => g.key),enchant.map(e => e.key)]);
      if (!cache.has(tag)) {
        const { entries } = region(options, prices);
        const key = JSON.stringify(entries);
        if (!indices.has(key)) {
          indices.set(key, groups.length);
          groups.push({ entries });
        }
        cache.set(tag, indices.get(key));
      }
      hosts.push([slot,c.key,cache.get(tag)]);
    }
    markets.push({ snapshot, realm, hosts, gaps });
  }
  return { version: 1, groups, markets };
}

export function incomingCatalog(folder, sources) {
  return catalog(metadata(folder), sources);
}

// Rebuild commands and eligibility from the final hosts. Do not read the
// exported catalog, selected group's entries, or any prices from Python.
export function checkMixed(plan, { gear, retained, candidate, incoming, prices, equipment, receipt }) {
  const { snapshot, realm, parts, cost, total, enhancements } = plan;
  assert.ok(Number.isSafeInteger(total) && total > cost && total <= budget, "combined budget");
  assert.equal(equipment({ snapshot, realm, parts, cost }).cost, cost);
  const commands = new Map(), changed = new Map();
  const purchases = parts.map(([slotType, variantKey, auctionId, lotCostCopper]) => {
    const c = candidate.get(variantKey);
    const slot = slotName(slotType);
    changed.set(slotType, c);
    commands.set(slot, command(slot, c.change));
    return { slotType, variantKey, auctionId, lotCostCopper, itemId:c.change.itemId, quantity:1 };
  });

  // One commodity can occur on both purchased and retained hosts. First
  // prove every assignment independently, then reserve the total quantity.
  const allowed = new Map();
  let incomingCount = 0;
  const upgrades = enhancements.map(entry => {
    assert.ok(Array.isArray(entry) && entry.length === 4 && jewelry.includes(entry[0]));
    const [host, kind, id, item] = entry, slot = slotName(host);
    const c = changed.get(host);
    const goods = c ? incoming(host, c) : retained;
    const match = goods.entries?.find(e => e.id === id && e.kind === kind && e.item === item && e.slots.includes(slot));
    assert.ok(match, "enhancement not allowed on final host");
    if (c) incomingCount++;
    else if (!commands.has(slot)) commands.set(slot, retainedCommand(gear, slot));
    commands.set(slot, commands.get(slot) + "," + kind + "_id=" + id);
    const key = JSON.stringify([kind,id,item]);
    if (!allowed.has(key)) allowed.set(key, { ...match, slots:[] });
    const combined = allowed.get(key);
    assert.equal(combined.category, match.category);
    combined.slots.push(slot);
    return [slot,kind,id,item];
  });
  assert.ok(incomingCount, "missing enhanced incoming jewelry");
  assert.deepEqual([...commands.values()].sort(), plan.commands);
  const consumables = verify({ entries:[...allowed.values()] }, prices, { cost:total - cost, parts:upgrades });
  const result = { purchases, itemsCopper:cost, totalCopper:total, enhancement:{ configuration:{ consumables } } };
  assert.ok(receipt({ result, budgetCopper:budget }).exact, "combined purchase mismatch");
}

export function incomingReceipts(folder, sources, bytes, manifest) {
  if (manifest) assert.equal(hash("sha256",bytes), manifest.sha256);
  const entries = receiptLines(bytes);
  if (manifest) assert.equal(entries.length, manifest.count);
  const pending = new Map(), seen = new Set();
  for (const { plan } of entries) {
    const key = JSON.stringify([plan.snapshot,plan.realm]);
    const id = JSON.stringify([key,plan.commands]);
    assert.ok(!seen.has(id), "duplicate incoming proposal");
    seen.add(id);
    if (!pending.has(key)) pending.set(key, []);
    pending.get(key).push(plan);
  }
  const gear = equippedGear(folder), slots = choices(gear), items = metadata(folder);
  for (const { source, row } of sources) {
    const key = JSON.stringify([row.snapshot,row.realm]);
    if (!pending.has(key)) continue;
    const { prices } = source;
    const cache = new Map();
    const context = {
      gear, prices, retained:region(slots, prices),
      candidate:new Map(row.candidates.map(c => [c.key,c])),
      equipment:checker(row, source, prices), receipt:receiptChecker(source.offers, prices),
      incoming(host, c) {
        const tag = JSON.stringify([host,c.key]);
        if (!cache.has(tag)) cache.set(tag, resolveHost(host, itemFor(items,c), prices));
        return cache.get(tag);
      },
    };
    for (const plan of pending.get(key)) checkMixed(plan, context);
    pending.delete(key);
  }
  assert.equal(pending.size, 0, "unknown incoming market");
  return entries.map(e => e.summary);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [folder, file] = process.argv.slice(2);
  const sources = load(join(folder,"market"));
  if (file) {
    for (const result of incomingReceipts(folder, sources, readFileSync(file))) {
      console.log(JSON.stringify(result));
    }
  } else console.log(JSON.stringify(incomingCatalog(folder, sources)));
}
