// Re-run actual, eligible variants whose complete auction identity matches a
// captured Blizzard preview. A template with different bonuses is not a control.
import assert from "node:assert/strict";
import { createHash, hash } from "node:crypto";
import { createReadStream, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { auctionVariantKey } from "../lib/wow/auctionItemVariant.ts";
import { nativeMatchesItemReference } from "../lib/wow/auctionItemReference.ts";
const { GILDRA_CATALOG_SOURCE: source, GILDRA_CATALOG_AUDIT: target, GILDRA_ROTATION_SIMC: binary } = process.env;
const stage = process.argv[2];
assert.ok(["select", "verify"].includes(stage));
assert.notEqual(resolve(source), resolve(target));
const read = (file) => JSON.parse(readFileSync(file));
const digest = createHash("sha256");
if (stage === "verify") for await (const chunk of createReadStream(binary)) digest.update(chunk);
const build = digest.digest("hex");
const profiles = new Set();
let rejected = 0;
for (const snapshot of ["eu-20261225-0622", "us-20261225-0018"]) {
  const dir = join("tests/auction/completion/fixtures", snapshot);
  const refs = new Map();
  for (const path of [
    "references.json",
    "trinkets/trinket.references.json",
    ...(snapshot.startsWith("us") ? ["neck.references.json"] : []),
  ]) {
    for (const ref of read(join(dir, path))) {
      if (!ref.stats.length) continue;
      const key = auctionVariantKey(ref.offer);
      if (refs.has(key)) assert.deepEqual(refs.get(key), ref);
      refs.set(key, ref);
    }
  }
  const files = readdirSync(source)
    .filter((f) => f.startsWith(snapshot + ".") && f.endsWith(".input.json"))
    .sort();
  assert.equal(files.length, 40);
  const keys = new Set(),
    mismatches = new Map();
  let total = 0;
  for (const f of files) {
    const input = read(join(source, f));
    assert.equal(f, snapshot + "." + input.spec + ".input.json");
    profiles.add(input.spec);
    input.variants = input.variants.filter((v) => refs.has(v.key));
    const common = [102483, 245750, 245829, 245846, 245855];
    const expected = snapshot.startsWith("us") ? [...common, 219672, 222653, 222680] : [...common, 32658];
    assert.deepEqual(
      input.variants.map((v) => v.change.itemId).sort((a, b) => a - b),
      expected.sort((a, b) => a - b),
    );
    for (const v of input.variants) {
      assert.equal(v.key, auctionVariantKey(v.change));
      keys.add(v.key);
      total++;
    }
    const raw = JSON.stringify(input);
    if (stage === "select") {
      writeFileSync(join(target, f), raw);
      continue;
    }
    assert.equal(readFileSync(join(target, f), "utf8"), raw);
    for (let start = 0; start < input.variants.length; start += 64) {
      const page = read(
        join(target, f.replace(".input.json", ".pages"), String(start).padStart(5, "0") + ".json"),
      );
      assert.equal(page.build, build);
      assert.equal(page.result.engine, "SimulationCraft 1210-01 · 18428cd");
      assert.equal(page.source, hash("sha256", raw));
      assert.equal(page.probe, input.spec === "frost-death-knight" ? "isolated-main-hand-v1" : undefined);
      const block = input.variants.slice(start, start + 64);
      assert.equal(page.result.variants.length, block.length);
      for (const [i, v] of block.entries()) {
        const native = page.result.variants[i],
          ref = refs.get(v.key);
        assert.equal(native.key, v.key);
        assert.equal(native.metadataVersion, 3);
        assert.equal(native.enhancements.status, "verified");
        for (const field of ["inventoryType", "itemClassId", "itemSubclassId"])
          assert.equal(native[field], v[field]);
        assert.equal(native.itemId, v.change.itemId);
        if (!nativeMatchesItemReference(ref, native, true)) {
          const list = mismatches.get(v.key) ?? [];
          list.push(input.spec);
          mismatches.set(v.key, list);
        }
      }
    }
  }
  const failures = [...mismatches].map(([key, specs]) => ({ key, itemId: refs.get(key).offer.itemId, specs }));
  const result = { snapshot, distinct: keys.size, total };
  if (stage === "verify") {
    result.rejected = failures.reduce((s, f) => s + f.specs.length, 0);
    rejected += result.rejected;
    writeFileSync(
      join(target, snapshot + ".comparison.json"),
      JSON.stringify({ ...result, build, failures }, null, 2) + "\n",
    );
  }
  console.log(result);
}
assert.equal(profiles.size, 40);
assert.equal(rejected, 0, "Blizzard item control mismatch");
