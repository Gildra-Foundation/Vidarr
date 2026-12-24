import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { captureMarket } from "../../../scripts/capture-auction-market.mjs";
import { readMarket } from "../../../scripts/replay-auction-region.mjs";
const token = async () => "secret";
const fake =
  (delta = 0) =>
  async (url, { headers, redirect }) => {
    assert.equal(headers.Authorization, "Bearer secret");
    assert.equal(redirect, "error");
    const goods = url.includes("commodities");
    const auctions = [{ id: 1, item: { id: 123 }, quantity: 1, ...(goods ? { unit_price: 5 } : { buyout: 20 }) }];
    const date = Math.floor(Date.now() / 60000) * 60000;
    return Response.json(
      { auctions, _links: { href: "private" } },
      { headers: { "last-modified": new Date(date - (goods ? 0 : delta)).toUTCString() } },
    );
  };
test("archive captures only synchronized public listings and checks inflated bytes", async (t) => {
  const root = await mkdtemp(join(tmpdir(), "region-"));
  t.after(() => rm(root, { recursive: true, force: true }));
  const { dir, manifest } = await captureMarket(root, "eu", [1925], fake(), token);
  const { prices, realms } = readMarket(dir);
  assert.deepEqual(prices[123].ladder, [[5, 1]]);
  assert.equal(realms.get(1925).offers[0].buyoutCopper, 20);
  assert.ok(!JSON.stringify(manifest).includes("secret"));
  manifest.files[1].sha256 = "0".repeat(64);
  await writeFile(join(dir, "manifest.json"), JSON.stringify(manifest));
  assert.throws(() => readMarket(dir), assert.AssertionError);
  await assert.rejects(captureMarket(root, "eu", [1925], fake(60000), token), /different_market_updates/);
  await assert.rejects(captureMarket(root, "eu", [1925, 1925], fake(), token), /invalid_realm_set/);
  await assert.rejects(captureMarket(root, "eu.invalid", [1925], fake(), token), /invalid_market_key/);
});
