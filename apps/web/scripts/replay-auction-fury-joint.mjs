// M71. Read physical purchases in input order. The fingerprint covers the exact
// JSONL line excluding its terminator. Emit nothing unless every receipt passes.
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { correctedVariant, readAnswers } from "./audit-auction-fury-correction.mjs";
import { furyMarkets, furyReceiptChecker } from "./replay-auction-fury-receipts.mjs";

export function verifyJoint(lines, markets, answers) {
  const inputs = lines.map((line, index) => {
    const row = JSON.parse(line);
    assert.ok(["single", "pair", "joint"].includes(row.kind) && row.consumable == null, "expected equipment only");
    return { row, index, receipt: hash("sha256", line) };
  });
  assert.ok(inputs.length, "empty input");
  const results = [];
  for (const { snapshot, market, prices, records, native } of markets) {
    const current = new Map();
    const check = furyReceiptChecker(market, prices, records, current);
    for (const { row, index, receipt } of inputs) {
      if (market.connectedRealmId !== row.realm) continue;
      assert.ok(!results[index], "ambiguous realm");
      try {
        for (const [, key] of row.parts) {
          if (current.has(key)) continue;
          const variant = native.get(key);
          assert.ok(variant, "missing native metadata");
          current.set(key, correctedVariant(variant, answers.get(snapshot + ".fury-warrior/" + key)));
        }
        results[index] = { index, receipt, snapshot, ...check(row), compatible: true, priceVerified: true };
      } catch (error) {
        throw new Error("receipt[" + index + "] " + error.message, { cause: error });
      }
    }
  }
  for (const { index } of inputs) assert.ok(results[index], "unknown realm for receipt[" + index + "]");
  return results;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [pages, rust, source] = process.argv.slice(2);
  assert.ok(pages && rust && source, "expected M49 catalog, M69 answers.txt and receipts.jsonl");
  const lines = readFileSync(source, "utf8").split(/\r?\n/);
  if (lines.at(-1) === "") lines.pop();
  const answers = await readAnswers(rust);
  for (const row of verifyJoint(lines, furyMarkets(pages), answers)) console.log(JSON.stringify(row));
}
