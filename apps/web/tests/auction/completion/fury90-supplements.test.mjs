import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { supplements } from "../../../scripts/session-auction-fury90.mjs";
import { incomingReceipts } from "../../../scripts/mixed-auction-fury90.mjs";

test("the session requires both the selected mode and complete manifest-file pairs", t => {
  const folder = mkdtempSync(join(tmpdir(),"fury-mixed-"));
  t.after(() => rmSync(folder,{ recursive:true }));
  const files = (data) => writeFileSync(join(folder,"run.json"), JSON.stringify(data));
  assert.deepEqual(supplements(folder,false),{ extension:null,baskets:null,incoming:null });
  assert.throws(() => supplements(folder,true), /incoming manifest/);

  const info = { sha256:"source", count:1, path:"ignored" };
  files({ baskets:info });
  assert.throws(() => supplements(folder,false), /incomplete baskets/);
  writeFileSync(join(folder,"baskets.jsonl"), "");
  assert.equal(supplements(folder,false).baskets.path, join(folder,"baskets.jsonl"));
  files({ baskets:info, incoming:info, extension:info });
  assert.throws(() => supplements(folder,true), /incomplete extension/);
  writeFileSync(join(folder,"additional.jsonl"), "");
  assert.throws(() => supplements(folder,true), /incomplete incoming/);
  writeFileSync(join(folder,"incoming.jsonl"), "");
  assert.throws(() => supplements(folder,false), /incoming manifest/);
  const loaded = supplements(folder,true);
  assert.equal(loaded.incoming.path, join(folder,"incoming.jsonl"));
  assert.equal(loaded.extension.path, join(folder,"additional.jsonl"));
  files({ baskets:info, extension:info });
  assert.throws(() => supplements(folder,false), /incomplete incoming/);
});

test("incomplete or duplicated incoming plans fail before receipt publication", () => {
  const row = { snapshot:"eu", realm:1, commands:["same"] };
  const raw = Buffer.from([row,row].map(r => JSON.stringify(r)).join("\n"));
  const sha256 = hash("sha256",raw);
  const check = (count, digest = sha256) => incomingReceipts("",[],raw,{ count, sha256:digest });
  assert.throws(() => check(2,"wrong"), assert.AssertionError);
  assert.throws(() => check(1), assert.AssertionError);
  assert.throws(() => check(2), /duplicate incoming/);
});
