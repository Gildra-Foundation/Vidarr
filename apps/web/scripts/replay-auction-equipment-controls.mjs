import assert from "node:assert/strict";
import { controlRows, controlBuild } from "./replay-auction-control-pages.mjs";
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { auctionVariantChange, auctionVariantKey } from "../lib/wow/auctionItemVariant.ts";
import { nativeMatchesItemReference } from "../lib/wow/auctionItemReference.ts";
import budget from "../data/wow/auction-enhancements/trinket-budget.json" with { type: "json" };

// Synthetic test input only. Read a point from the pinned curve to test
// the stat allocation at the published level. Never infer a lot's drop.
function preview(ref) {
  const o = ref.offer;
  if (o.contextId || o.modifiers.length || o.bonusIds.length !== 1) return o;
  const [bonus] = o.bonusIds;
  const track = { 6655: 6654, 6659: 6658 }[bonus] ?? bonus;
  if (![6654, 6658, 13617].includes(track)) return o;
  const { offset, points } = budget.tracks[track];
  const value = track === 13617 ? ref.itemLevel : points.find(([, y]) => y + offset === ref.itemLevel)?.[0];
  assert.ok(Number.isInteger(value) && value >= 1 && value <= 90);
  if (track === 13617)
    assert.deepEqual(points, [
      [1, 1],
      [80, 80],
    ]);
  return { ...o, modifiers: [{ type: 9, value }] };
}
const { GILDRA_CATALOG_SOURCE: source, GILDRA_CATALOG_AUDIT: target, GILDRA_ROTATION_SIMC: binary } = process.env;
const stage = process.argv[2];
assert.ok(["select", "verify"].includes(stage));
assert.notEqual(resolve(source), resolve(target));
const read = (file) => JSON.parse(readFileSync(file));
const build = stage === "verify" ? await controlBuild(binary) : undefined;
const beforeDir = process.env.GILDRA_CONTROL_PAGES;
const beforeBuild =
  stage === "verify" && beforeDir ? await controlBuild(process.env.GILDRA_CONTROL_SIMC) : undefined;
const profiles = new Set();
for (const snapshot of ["eu-20261225-0622", "us-20261225-0018"]) {
  const dir = join("tests/auction/completion/fixtures", snapshot);
  const refs = new Map(read(join(dir, "equipment.references.json")).map((r) => [r.offer.itemId, r]));
  const files = readdirSync(source)
    .filter((f) => f.startsWith(snapshot + ".") && f.endsWith(".input.json"))
    .sort();
  assert.equal(files.length, 40);
  const exact = new Set();
  const records = [];
  let recovered = 0;
  const ids = new Map();
  for (const file of files) {
    const input = read(join(source, file));
    assert.equal(file, snapshot + "." + input.spec + ".input.json");
    profiles.add(input.spec);
    const controls = new Map();
    for (const v of input.variants) {
      const c = v.change;
      if (["neck", "finger1", "trinket1"].includes(c.slot) || c.contextId || c.modifiers.length) continue;
      const ref = refs.get(c.itemId);
      assert.ok(ref);
      assert.equal(auctionVariantKey(c), v.key);
      const actual = auctionVariantKey(ref.offer) === v.key;
      const offer = actual ? ref.offer : preview(ref);
      const key = auctionVariantKey(offer);
      if (ids.has(c.itemId)) assert.equal(ids.get(c.itemId), v.key);
      ids.set(c.itemId, v.key);
      if (actual) exact.add(c.itemId);
      assert.ok(!controls.has(key));
      const { lots, ...probe } = v;
      controls.set(key, { ...probe, key, change: auctionVariantChange(offer, c.slot) });
    }
    input.variants = [...controls.values()];
    assert.ok(input.variants.length);
    const old = beforeBuild ? controlRows(stage, beforeDir, beforeBuild, file, input) : null;
    for (const native of controlRows(stage, target, build, file, input)) {
      const ref = refs.get(native.itemId);
      const same = exact.has(native.itemId);
      const kind = same ? "auction" : ref.offer.bonusIds.length ? "curve" : "base";
      const matched = nativeMatchesItemReference(ref, native, true);
      if (old) {
        const previous = old.next().value;
        const { intellect: from, ...oldStats } = previous.stats;
        const { intellect: to, ...newStats } = native.stats;
        assert.deepEqual({ ...previous, stats: oldStats }, { ...native, stats: newStats });
        if (from !== to) {
          assert.ok(to > from && matched && !nativeMatchesItemReference(ref, previous, true));
          recovered++;
        }
      }
      // Do not count unmodeled defensive stats or empty stat blocks as DPS proofs.
      const extra = ref.stats.filter((s) => s.type.endsWith("_RESISTANCE") || s.type === "DODGE_RATING");
      const status = !matched
        ? "mismatch"
        : extra.length
          ? "partial"
          : !ref.weapon && !ref.stats.length
            ? "levelsOnly"
            : "matched";
      records.push({ spec: input.spec, id: native.itemId, kind, status });
      if (!matched) {
        // Keep the known 0 vs 1 endpoints as explicit rejections. Never change combat rolls.
        assert.equal(kind, "auction");
        assert.equal(native.weapon.minDamage, 0);
        assert.equal(ref.weapon.minDamage, 1);
        assert.equal(native.weapon.maxDamage, 1);
        assert.equal(ref.weapon.maxDamage, 1);
        assert.equal(native.weapon.speedSeconds, ref.weapon.speedSeconds);
        assert.equal(native.weapon.dps, 0.5 / native.weapon.speedSeconds);
        assert.ok(Math.abs(ref.weapon.dps - 1 / ref.weapon.speedSeconds) < 0.001);
        assert.equal(native.itemLevel, ref.itemLevel);
        assert.equal(native.requiredLevel, ref.requiredLevel);
        assert.deepEqual(native.stats, {});
        assert.deepEqual(ref.stats, []);
      }
    }
  }
  const eu = snapshot.startsWith("eu");
  assert.equal(ids.size, refs.size);
  assert.equal(ids.size, eu ? 186 : 113);
  assert.equal(exact.size, eu ? 42 : 51);
  if (stage === "verify") {
    const rejected = records.filter((r) => r.status === "mismatch");
    assert.deepEqual([...new Set(rejected.map((r) => r.id))], [eu ? 245955 : 4565]);
    const counts = {};
    for (const row of records) {
      const group = row.kind + "." + row.status;
      const count = (counts[group] ??= { checks: 0, ids: new Set() });
      count.checks++;
      count.ids.add(row.id);
    }
    const summary = Object.fromEntries(Object.entries(counts).map(([k, v]) => [k, [v.ids.size, v.checks]]));
    if (beforeBuild) assert.equal(recovered, eu ? 203 : 76);
    console.log(snapshot, summary, beforeBuild ? { recovered } : {});
    writeFileSync(
      join(target, snapshot + ".equipment.json"),
      JSON.stringify(
        { build, beforeBuild, recovered: beforeBuild ? recovered : undefined, summary, records },
        null,
        2,
      ) + "\n",
    );
  }
}
assert.equal(profiles.size, 40);
