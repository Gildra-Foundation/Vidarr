import assert from "node:assert/strict";
import { hash, createHash } from "node:crypto";
import { createReadStream, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
const read = (file) => JSON.parse(readFileSync(file));
export async function controlBuild(binary) {
  const digest = createHash("sha256");
  for await (const chunk of createReadStream(binary)) digest.update(chunk);
  return digest.digest("hex");
}
export function* controlRows(stage, target, build, f, input) {
  assert.ok(["select", "verify"].includes(stage));
  assert.equal(input.characterLevel, 90);
  assert.ok(input.variants.length);
  assert.equal(new Set(input.variants.map((v) => v.key)).size, input.variants.length);
  const raw = JSON.stringify(input);
  if (stage === "select") {
    writeFileSync(join(target, f), raw);
    return;
  }
  assert.equal(readFileSync(join(target, f), "utf8"), raw);
  for (let start = 0; start < input.variants.length; start += 64) {
    const page = read(join(target, f.replace(".input.json", ".pages"), String(start).padStart(5, "0") + ".json"));
    assert.equal(page.build, build);
    assert.equal(page.result.engine, "SimulationCraft 1210-01 · 18428cd");
    assert.equal(page.source, hash("sha256", raw));
    assert.equal(page.probe, input.spec === "frost-death-knight" ? "isolated-main-hand-v1" : undefined);
    const block = input.variants.slice(start, start + 64);
    assert.equal(page.result.variants.length, block.length);
    for (const [i, v] of block.entries()) {
      const native = page.result.variants[i];
      assert.equal(native.key, v.key);
      assert.equal(native.metadataVersion, 3);
      assert.equal(native.enhancements.status, "verified");
      for (const field of ["inventoryType", "itemClassId", "itemSubclassId"])
        assert.equal(native[field], v[field]);
      assert.equal(native.itemId, v.change.itemId);
      assert.ok(!native.error);
      yield native;
    }
  }
}
