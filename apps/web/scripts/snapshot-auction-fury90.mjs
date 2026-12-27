// Workers decode independent snapshots with the same verified reader as M85.
import assert from "node:assert/strict";
import { Worker, isMainThread, parentPort, workerData } from "node:worker_threads";
import { markets, snapshots } from "./replay-auction-fury81.mjs";
import { intake } from "./replay-auction-fury90.mjs";

export function prepare(source, raw = intake(source)) {
  const { snapshot, realm, prices, records } = source;
  const admitted = new Set(raw.admitted.map(({ lot }) => lot[0]));
  const offers = source.offers.filter((o) => admitted.has(o.auctionId));
  assert.equal(offers.length, admitted.size);
  assert.equal(admitted.size, raw.admitted.length);
  return { source: { snapshot, realm, prices, records, offers }, raw };
}

// Filter only after full intake and classification. Retain every original offer
// used by the selector and receipt checker, plus the complete price ladders.
export function compactSnapshot(scopes) {
  const records = new Map();
  for (const { source } of scopes) {
    for (const { itemId } of source.offers) {
      assert.ok(source.records.has(itemId), "missing item restriction");
      records.set(itemId, source.records.get(itemId));
    }
  }
  for (const { source } of scopes) source.records = records;
  return scopes;
}

export function readGroup(names) {
  return names.flatMap((name) => compactSnapshot(Array.from(markets([name]), (market) => prepare(market))));
}

function result(worker) {
  return new Promise((resolve, reject) => {
    let scopes;
    worker.once("error", reject);
    worker.once("messageerror", reject);
    worker.on("message", (value) => {
      if (scopes !== undefined) reject(new Error("duplicate snapshot response"));
      scopes = value;
    });
    worker.once("exit", (code) => {
      if (code !== 0 || !Array.isArray(scopes)) return reject(new Error("incomplete snapshot worker"));
      resolve(scopes);
    });
  });
}

function start(names) {
  return new Worker(new URL(import.meta.url), { workerData: { job: "fury90", names } });
}

export async function parallelScopes(count, spawn = start) {
  assert.ok(Number.isInteger(count) && count >= 1 && count <= snapshots.length);
  const workers = [];
  try {
    // Contiguous groups and Promise.all keep both manifest and realm order
    // independent of completion order. A group shares one copy of each ladder.
    const groups = await Promise.all(Array.from({ length: count }, async (_, i) => {
      const names = snapshots.slice(
        Math.floor(i * snapshots.length / count),
        Math.floor((i + 1) * snapshots.length / count),
      );
      const worker = spawn(names);
      workers.push(worker);
      const scopes = await result(worker);
      assert.deepEqual([...new Set(scopes.map(({ raw }) => raw.snapshot))], names);
      for (const { source, raw } of scopes) {
        assert.equal(source.snapshot, raw.snapshot);
        assert.equal(source.realm, raw.realm);
      }
      return scopes;
    }));
    return groups.flat();
  } catch (error) {
    await Promise.allSettled(workers.map((worker) => worker.terminate()));
    throw error;
  }
}

if (!isMainThread && workerData?.job === "fury90") {
  parentPort.postMessage(readGroup(workerData.names));
}
