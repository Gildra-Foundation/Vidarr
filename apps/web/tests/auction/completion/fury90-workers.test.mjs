import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { test } from "node:test";
import { snapshots } from "../../../scripts/replay-auction-fury81.mjs";
import { parallelism } from "../../../scripts/session-auction-fury90.mjs";
import { compactSnapshot, parallelScopes } from "../../../scripts/snapshot-auction-fury90.mjs";

test("the legacy session stays sequential and explicit worker counts stay bounded", () => {
  assert.equal(parallelism([]), 0);
  for (const n of [1, 2, 3, 4]) assert.equal(parallelism(["--parallel", String(n)]), n);
  for (const v of ["0", "5", "1.5", "-1", "3extra"]) assert.throws(() => parallelism(["--parallel", v]));
  assert.throws(() => parallelism(["--parallel"]));
  assert.throws(() => parallelism(["--parallel", "2", "unexpected"]));
});

test("snapshot compaction only prunes restrictions and retains exact physical stock", () => {
  const prices = { 777: { ladder: [[4, 1], [6, 8]] }, 888: { ladder: [[11, 12]] } };
  const records = new Map([[1, { id: 1 }], [2, { id: 2 }], [3, { id: 3 }]]);
  const scopes = [1, 2].map((itemId) => ({
    source: { prices, records, offers: [{ itemId, bonusIds: [9, 2, 9] }, { itemId, bonusIds: [2, 9] }] },
    raw: { total: 4, counts: { skipped: 2 } },
  }));
  const [first, second] = structuredClone(compactSnapshot(scopes));
  assert.equal(first.source.records, second.source.records);
  assert.deepEqual([...first.source.records.keys()], [1, 2]);
  assert.equal(records.size, 3);
  assert.equal(first.source.prices, second.source.prices);
  assert.deepEqual(first.source.prices, prices);
  assert.deepEqual(first.source.offers, scopes[0].source.offers);
  assert.deepEqual(second.source.offers, scopes[1].source.offers);
  assert.deepEqual(second.raw, scopes[1].raw);
  assert.throws(() => compactSnapshot([{ source: { records, offers: [{ itemId: 99 }] } }]));
});

function fakeWorkers() {
  const workers = [];
  function spawn(names) {
    const worker = Object.assign(new EventEmitter(), {
      names,
      terminate() { this.stopped = true; },
      complete() {
        this.emit("message", names.flatMap((snapshot) => [7, 5].map((realm) => ({
          source: { snapshot, realm }, raw: { snapshot, realm },
        }))));
        this.emit("exit", 0);
      },
    });
    workers.push(worker);
    return worker;
  }
  return { workers, spawn };
}

test("all thread counts preserve the original snapshot and manifest realm order", async () => {
  for (const count of [1, 2, 3, 4]) {
    const { workers, spawn } = fakeWorkers();
    const promise = parallelScopes(count, spawn);
    assert.equal(workers.length, count);
    assert.deepEqual(workers.flatMap((w) => w.names), snapshots);
    for (const worker of workers.reverse()) worker.complete();
    assert.deepEqual((await promise).map(({ raw }) => raw),
      snapshots.flatMap((snapshot) => [7, 5].map((realm) => ({ snapshot, realm }))));
  }
});

test("worker failure or incomplete replies stop all readers before publication", async () => {
  for (const fail of [
    (w) => w.emit("error", new Error("archive hash mismatch")),
    (w) => w.emit("exit", 0),
    (w) => w.emit("exit", 1),
    (w) => { w.emit("message", []); w.emit("exit", 0); },
    (w) => { w.emit("message", []); w.complete(); },
  ]) {
    const { workers, spawn } = fakeWorkers();
    const promise = parallelScopes(2, spawn);
    fail(workers[0]);
    await assert.rejects(promise);
    assert.ok(workers.every((w) => w.stopped));
  }
});
