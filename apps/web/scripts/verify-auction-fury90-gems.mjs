// M82. Independent receipt and command replay from raw realm and regional ladders.
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { budget, slotName } from "./replay-auction-fury81.mjs";
import { load } from "./select-auction-fury90.mjs";
import { checker } from "./verify-auction-fury90.mjs";
import { choices, region, verify } from "./replay-auction-fury90-gems.mjs";

export function command(slot, change) {
  const { itemId, contextId, bonusIds, modifiers } = change;
  const mods = new Map(modifiers.map((m) => [m.type, m.value]));
  assert.equal(mods.size, modifiers.length);
  assert.ok([...mods.keys()].every((k) => [9, 28, 29, 30].includes(k) || (k >= 38 && k <= 51)));
  const fields = [slot + "=" + (slot.startsWith("trinket") ? "" : "gildra_candidate"), "id=" + itemId, "source=local"];
  if (contextId) fields.push("context=" + contextId);
  if (mods.has(9)) fields.push("drop_level=" + mods.get(9));
  if (mods.has(28)) fields.push("content_tuning=" + mods.get(28));
  const stats = [29, 30].filter((k) => mods.has(k)).map((k) => mods.get(k));
  if (stats.length) fields.push("crafted_stats=" + stats.join("/"));
  if (bonusIds.length) fields.push("bonus_id=" + bonusIds.join("/"));
  return fields.join(",");
}

export function retainedCommand(gear, slot) {
  const { name, encoded_item: raw } = gear[slot];
  assert.ok(raw.startsWith(name + ",id="));
  return slot + "=" + raw.slice(name.length);
}

export function replay(row, gear, changes, goods, prices, equipment) {
  const { snapshot, realm, parts, cost, total, enhancements } = row;
  assert.ok(Number.isSafeInteger(total) && total >= cost && total <= budget);
  const check = equipment({ snapshot, realm, parts, cost });
  assert.equal(check.cost, cost);
  const cmds = [], replaced = new Set(), retained = new Map();
  for (const [slot, key] of parts) {
    const label = slotName(slot);
    replaced.add(label);
    cmds.push(command(label, changes.get(key)));
  }
  const upgrades = enhancements.map(([host, kind, id, item]) => {
    const slot = slotName(host);
    assert.ok(!replaced.has(slot), "enhancement host replaced");
    if (!retained.has(slot)) retained.set(slot, retainedCommand(gear, slot));
    retained.set(slot, retained.get(slot) + "," + kind + "_id=" + id);
    return [slot, kind, id, item];
  });
  assert.deepEqual([...cmds, ...retained.values()].sort(), row.commands);
  if (upgrades.length) verify(goods, prices, { cost: total - cost, parts: upgrades });
  else assert.equal(total, cost);
}

// Additional proposals depend on the freshly measured first-pass responses.
// Verify their transport separately, then replay each as strictly as M82.
export function extensionRows(bytes, manifest) {
  assert.equal(hash("sha256",bytes),manifest.sha256);
  const rows = bytes.toString().trim().split("\n").map((s) => JSON.parse(s));
  assert.equal(rows.length,manifest.count);
  const seen = new Set();
  for (const {snapshot,realm,commands,parts} of rows) {
    assert.ok(parts.length >= 1 && parts.length <= 16);
    const key = JSON.stringify([snapshot,realm,commands]);
    assert.ok(!seen.has(key),"duplicate joint proposal");
    seen.add(key);
  }
  return rows;
}

// Shared by the standalone M96 verifier and the optional session supplement.
export function retainedEquipment(plan) {
  assert.deepEqual(plan.parts, [], "equipment purchase");
  assert.equal(plan.cost, 0, "equipment cost");
  return { cost: 0 };
}

export function retainedBasket(plan) {
  retainedEquipment(plan);
  assert.ok(Array.isArray(plan.enhancements) && plan.enhancements.length, "empty basket");
  for (const entry of plan.enhancements) {
    assert.ok(Array.isArray(entry) && entry.length === 4, "invalid enhancement");
    assert.ok(["NECK", "FINGER_1", "FINGER_2"].includes(entry[0]), "invalid host");
  }
}

export function receiptLines(bytes) {
  const decoder = new TextDecoder("utf-8", { fatal: true });
  const result = [];
  for (let start = 0; start < bytes.length;) {
    const lf = bytes.indexOf(10, start);
    const line = bytes.subarray(start, lf < 0 ? bytes.length : lf);
    start += line.length + 1;
    const plan = JSON.parse(decoder.decode(line));
    const summary = { receipt:hash("sha256", line), index:result.length, total:plan.total };
    result.push({ plan, summary });
  }
  return result;
}

export function basketRows(bytes, manifest, existing) {
  assert.equal(hash("sha256", bytes), manifest.sha256);
  const rows = receiptLines(bytes).map(v => v.plan);
  assert.equal(rows.length, manifest.count);
  const key = row => JSON.stringify([row.snapshot,row.realm,row.commands]);
  const seen = new Set(existing.map(key));
  for (const row of rows) {
    retainedBasket(row);
    const id = key(row);
    assert.ok(!seen.has(id), "duplicate retained basket");
    seen.add(id);
  }
  return rows;
}

export function equippedGear(folder) {
  const raw = readFileSync(join(folder,"gems/gear.json"));
  assert.equal(hash("sha256",raw),"8800b290347d9a5e4fabc1886f750380352bbb181d2dba02af40889657b119bb");
  return JSON.parse(raw);
}

export function audit(folder, file, sources = load(join(folder,"market")), extension = null, baskets = null) {
  const bytes = readFileSync(file);
  assert.equal(hash("sha256",bytes),"485b932eb642a5e96a858d9f2f28662b8a11b46094fe9ac73eee9e554ab6f4fd");
  const offers = bytes.toString().trim().split("\n").map((s) => JSON.parse(s));
  if (extension) {
    for (const row of extensionRows(readFileSync(extension.path), extension)) offers.push(row);
  }
  if (baskets) {
    for (const row of basketRows(readFileSync(baskets.path), baskets, offers)) offers.push(row);
  }
  const byMarket = new Map();
  for (const row of offers) {
    const key = JSON.stringify([row.snapshot, row.realm]);
    if (!byMarket.has(key)) byMarket.set(key, []);
    byMarket.get(key).push(row);
  }
  const gear = equippedGear(folder), slots = choices(gear), seen = new Set();
  const regions = new Map(), report = [];
  for (const {source, row} of sources) {
    const {snapshot, realm} = row;
    if (!regions.has(snapshot)) regions.set(snapshot, region(slots, source.prices));
    const changes = new Map(row.candidates.map((c) => [c.key, c.change]));
    const check = checker(row, source, source.prices);
    const counts = {snapshot,realm,checked:0,gear_only:0,enhancement_only:0,mixed:0,
      full_sockets:0,dual_enchants:0,repeat_commodity:0,maximum_copper:0};
    for (const plan of byMarket.get(JSON.stringify([snapshot,realm])) ?? []) {
      assert.ok(!seen.has(plan));
      seen.add(plan);
      replay(plan,gear,changes,regions.get(snapshot),source.prices,check);
      counts.checked++;
      counts.maximum_copper = Math.max(counts.maximum_copper,plan.total);
      const upgrades = plan.enhancements;
      if (upgrades.length) {
        counts[plan.parts.length ? "mixed" : "enhancement_only"]++;
        if (upgrades.filter((v)=>v[1]==="gem").length===3) counts.full_sockets++;
        if (upgrades.filter((v)=>v[1]==="enchant").length===2) counts.dual_enchants++;
        if (new Set(upgrades.map((v)=>v[3])).size<upgrades.length) counts.repeat_commodity++;
      } else counts.gear_only++;
    }
    assert.ok(counts.checked > 0);
    report.push(counts);
  }
  assert.equal(seen.size,offers.length);
  return [Object.keys(report[0]), ...report.map(Object.values)].map((fields) => fields.join(",")).join("\n") + "\n";
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href)
  process.stdout.write(audit(process.argv[2],process.argv[3]));
