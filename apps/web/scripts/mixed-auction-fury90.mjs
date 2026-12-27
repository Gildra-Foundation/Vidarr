// M103. Only the stat-only catalog is shared between incoming variants.
// Never merge physical lots, variant keys, or the commands used for combat.
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { hostChoices } from "./incoming-auction-fury90.mjs";
import { slotName } from "./replay-auction-fury81.mjs";
import { region } from "./replay-auction-fury90-gems.mjs";
import { load } from "./select-auction-fury90.mjs";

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

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const folder = process.argv[2];
  const sources = load(join(folder,"market"));
  console.log(JSON.stringify(incomingCatalog(folder, sources)));
}
