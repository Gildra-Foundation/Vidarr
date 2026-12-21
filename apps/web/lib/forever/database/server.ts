import "server-only";
import { readFile } from "node:fs/promises";
import { gunzip } from "node:zlib";
import { promisify } from "node:util";
import path from "node:path";
import { FOREVER_BUILD, isForeverType, type ForeverRecord, type ForeverType } from "./contract";

// Runtime-only files: never import this module from a client component.
const root = path.join(process.cwd(), "data/wow/forever/database");
const unzip = promisify(gunzip);
// The five record-type indexes stay for the life of the process (~34 MiB by the estimate below): every list
// and every search reads them, and a crawl through the records must not push them out of memory.
const indexes = new Map<string, unknown>();
// Record shards come and go: the most recently read, within the rest of the old 48 MiB budget.
const cache = new Map<string, { value: unknown; bytes: number }>();
const pending = new Map<string, Promise<unknown>>();
const CACHE_BYTES = 14 * 1024 * 1024;
let cacheBytes = 0;
async function read<T>(name: string, prepare: (value: unknown) => T = value => value as T, keep = false): Promise<T> {
  if (indexes.has(name)) return indexes.get(name) as T;
  const cached = cache.get(name);
  if (cached) {
    cache.delete(name);
    cache.set(name, cached);
    return cached.value as T;
  }
  let result = pending.get(name);
  if (!result) {
    result = (async () => {
      const bytes = await unzip(await readFile(path.join(root, name)));
      const value = prepare(JSON.parse(bytes.toString("utf8")));
      // Budget parsed objects and search strings conservatively, not compressed file sizes.
      const size = bytes.length * 3;
      if (keep) indexes.set(name, value);
      else if (size <= CACHE_BYTES) {
        while (cache.size && (cacheBytes + size > CACHE_BYTES || cache.size >= 48)) {
          const oldest = cache.keys().next().value!;
          cacheBytes -= cache.get(oldest)!.bytes;
          cache.delete(oldest);
        }
        cache.set(name, { value, bytes: size });
        cacheBytes += size;
      }
      return value;
    })().finally(() => pending.delete(name));
    pending.set(name, result);
  }
  return result as Promise<T>;
}
export async function foreverRecord(type: ForeverType, id: number): Promise<ForeverRecord | null> {
  if (!isForeverType(type) || !Number.isSafeInteger(id) || id <= 0) return null;
  const shard = await read<Record<string, ForeverRecord>>(`${type}/${id % 64}.json.gz`);
  const record=shard[String(id)] ?? null;
  if(record && (record.edition!=="forever" || record.build!==FOREVER_BUILD)) throw new Error("Forever snapshot identity mismatch");
  return record;
}
