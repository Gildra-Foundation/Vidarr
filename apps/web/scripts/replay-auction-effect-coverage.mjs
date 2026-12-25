// Summarize verified M51 pages with the same effect matching used in discovery.
import assert from "node:assert/strict";
import { createReadStream } from "node:fs";
import { createInterface } from "node:readline";
import { nativeEffectStatus } from "../lib/wow/auctionNativeEffects.ts";

const categories = [
  "invalid_level",
  "native_error",
  "catalog_mismatch",
  "profession_check",
  "enhancements_unverified",
  "empty",
  "registered",
  "missing",
  "unmatched",
  "unknown",
];
const marks = ["set", "unique", "sockets", "weaponGap"];
const cases = new Set(),
  totals = new Map(),
  unsupported = new Map();
const keys = ["total", ...categories, ...marks];
function count(key, n, status, row) {
  if (!totals.has(key)) totals.set(key, Object.fromEntries(keys.map((k) => [k, 0])));
  const counts = totals.get(key);
  counts.total += n;
  counts[status] += n;
  if (row.status !== "native_resolved") return;
  for (const [name, value] of Object.entries({
    set: row.setId,
    unique: row.unique,
    sockets: row.sockets,
    weaponGap: row.weaponGap,
  }))
    if (value) counts[name] += n;
}
for await (const line of createInterface({ input: createReadStream(process.argv[2]), crlfDelay: Infinity })) {
  const r = JSON.parse(line);
  const identity = JSON.stringify([r.snapshot, r.spec, r.key]);
  assert.ok(!cases.has(identity));
  cases.add(identity);
  const status =
    r.status === "native_resolved" ? nativeEffectStatus(r, "SimulationCraft 1210-01 · 18428cd") : r.status;
  assert.ok(categories.includes(status));
  const prefix = [r.snapshot, r.spec].join(",");
  count(prefix + ",variants,all", 1, status, r);
  if (["missing", "unmatched", "unknown"].includes(status)) {
    const key = [status, r.itemId, (r.nativeItemEffectsV1?.spells ?? []).map((s) => s.spellId).join("/")].join(
      ",",
    );
    unsupported.set(key, 1 + (unsupported.get(key) ?? 0));
  }
  const seen = new Set();
  for (const [realm, n] of r.lots) {
    assert.ok(!seen.has(realm) && Number.isSafeInteger(realm) && Number.isSafeInteger(n) && n > 0);
    seen.add(realm);
    count(prefix + ",lots," + realm, n, status, r);
  }
  assert.ok(seen.size);
}
assert.ok(cases.size);
console.log("snapshot,spec,unit,realm," + keys.join(","));
const summary = {};
for (const [key, c] of [...totals].sort(([a], [b]) => (a < b ? -1 : 1))) {
  assert.equal(
    c.total,
    categories.reduce((s, k) => s + c[k], 0),
  );
  const type = key.split(",")[2];
  const sum = (summary[type] ??= {});
  for (const k of keys) sum[k] = (sum[k] ?? 0) + c[k];
  console.log(key + "," + keys.map((k) => c[k]).join(","));
}
assert.equal(summary.variants.total, cases.size);
console.error(JSON.stringify({ summary, unverified: [...unsupported].sort((a, b) => b[1] - a[1]) }));
