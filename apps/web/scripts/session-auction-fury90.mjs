// One immutable realm/commodity intake per cold search. Only the original
// offers are consulted for stock and price validation after combat.
import assert from "node:assert/strict";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { pathToFileURL } from "node:url";
import { markets } from "./replay-auction-fury81.mjs";
import { parallelScopes, prepare } from "./snapshot-auction-fury90.mjs";
import { regionalCatalog } from "./replay-auction-fury90-gems.mjs";
import { selector } from "./select-auction-fury90.mjs";
import { audit } from "./verify-auction-fury90-gems.mjs";

export { prepare };

export function parallelism(args) {
  if (!args.length) return 0;
  assert.ok(args.length === 2 && args[0] === "--parallel" && /^[1-4]$/.test(args[1]), "expected --parallel 1..4");
  return Number(args[1]);
}

export function selectPrepared(scopes, select) {
  return scopes.map(({ source, raw }) => {
    const row = select(source, raw);
    // Keep the receipt verifier's independent physical inputs. The large
    // restriction maps and preliminary variant lists may now be released.
    const { offers, prices } = source;
    return { source: { offers, prices }, row };
  });
}

function save(path, data) {
  writeFileSync(path, data, { flag: "wx" });
}

function lines(data) {
  return data.map((x) => JSON.stringify(x) + "\n").join("");
}

export async function session(root, commands, threads = 0) {
  const folder = join(root, "m82");
  const market = join(folder, "market");
  const gems = join(folder, "gems");
  let scopes = threads ? await parallelScopes(threads) : Array.from(markets(), (m) => prepare(m));
  save(join(market, "raw.jsonl"), lines(scopes.map((s) => s.raw)));
  console.log("intake");
  for (const stage of ["catalog", "select", "verify"]) {
    const command = await commands.next();
    assert.equal(command.value, stage, "incomplete or out-of-order auction session");
    if (stage === "catalog") {
      const gear = JSON.parse(readFileSync(join(gems, "gear.json")));
      const result = regionalCatalog(gear, scopes.map((s) => s.source));
      save(join(gems, "catalog.json"), JSON.stringify(result) + "\n");
    } else if (stage === "select") {
      scopes = selectPrepared(scopes, selector(market));
      save(join(market, "eligible.jsonl"), lines(scopes.map((s) => s.row)));
    } else {
      const manifest = join(root, "picker/run.json");
      const extra = existsSync(manifest) && JSON.parse(readFileSync(manifest)).extension;
      const path = join(root, "picker/additional.jsonl");
      assert.equal(existsSync(path), Boolean(extra), "incomplete joint search");
      const receipt = audit(folder, join(root, "picker/offers.jsonl"), scopes, extra && { ...extra, path });
      save(join(root, "receipts.csv"), receipt);
    }
    console.log(stage);
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const commands = createInterface({ input: process.stdin, crlfDelay: Infinity });
  try {
    await session(process.argv[2], commands[Symbol.asyncIterator](), parallelism(process.argv.slice(3)));
  } finally {
    commands.close();
  }
}
