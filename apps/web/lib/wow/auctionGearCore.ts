import type { AuctionEffectGroup } from "./auctionGearEffects";
import type { AuctionGearOption } from "./auctionGearTypes";

type Kernel = {
  memory: WebAssembly.Memory;
  gear_version(): number;
  gear_alloc(length: number): number;
  gear_free(address: number, length: number): void;
  gear_run(op: number, data: number, length: number, cursor: number, slots: number, out: number, capacity: number): number;
};

let loaded: Kernel | undefined;
function kernel() {
  const path = process.env.GILDRA_GEAR_WASM;
  if (!path) return;
  if (loaded) return loaded;
  // Only the Node server owns the module. Never trace a player-supplied path.
  const bytes = process.getBuiltinModule("node:fs").readFileSync(path);
  const instance = new WebAssembly.Instance(new WebAssembly.Module(new Uint8Array(bytes)));
  const api = instance.exports as unknown as Kernel;
  if (api.gear_version() !== 1) throw new Error("gear_core_version");
  loaded = api;
  return api;
}

// Keep up to four immutable price tables in the server's WASM instance.
// The key is private to one traversal. A new snapshot, even at the same price,
// cannot pick up another job's table. No player or job objects are retained.
const tables = new Map<Float64Array, { ptr: number; size: number }>();
const maxTableCells = 131_072; // at most 4 MiB reserved across four jobs
function run(api: Kernel, op: number, input: Float64Array, cursor: readonly number[], capacity: number) {
  const size = input.length + cursor.length + capacity;
  const retain = op === 2 && size <= maxTableCells;
  const existing = retain ? tables.get(input) : undefined;
  if (existing && existing.size !== size) throw new Error("gear_core_capacity");
  if (existing) tables.delete(input);
  else if (retain && tables.size >= 4) {
    const [key, oldest] = tables.entries().next().value!;
    tables.delete(key);
    api.gear_free(oldest.ptr, oldest.size);
  }
  const ptr = existing?.ptr ?? api.gear_alloc(size);
  if (!ptr) throw new Error("gear_core_capacity");
  let stored = false;
  try {
    // The Rust allocator can grow linear memory on any intervening call.
    // Rebuild views from the current buffer, never retain a typed view.
    const view = new Float64Array(api.memory.buffer, ptr, size);
    if (!existing) view.set(input);
    view.set(cursor, input.length);
    const args = ptr + 8 * input.length, output = args + 8 * cursor.length;
    const n = api.gear_run(op, ptr, input.length, args, cursor.length, output, capacity);
    if (n < 0 || n > capacity) throw new Error("gear_core_input");
    const result = new Float64Array(api.memory.buffer, output, n).slice();
    if (retain) {
      tables.set(input, {ptr, size});
      stored = true;
    }
    return result;
  } finally { if (!stored) api.gear_free(ptr, existing?.size ?? size); }
}

/** Order equal scores by discovery order, including repair pairs in canonical order. */
export function rankGear<T>(entries: T[], score: (entry: T) => number, priority?: (entry: T) => number) {
  if (entries.length < 2) return entries;
  const api = kernel();
  if (!api) return entries.sort((a,b) => (priority ? priority(b) - priority(a) : 0) || score(b) - score(a));
  const input = new Float64Array(entries.length * 3);
  entries.forEach((value,i) => {
    input[i*3+1] = priority?.(value) ?? 0;
    input[i*3+2] = score(value);
  });
  const indices = run(api, 1, input, [], entries.length);
  if (indices.length !== entries.length) throw new Error("gear_core_rank");
  const original = entries.slice();
  indices.forEach((index,i) => { entries[i] = original[index]; });
  return entries;
}

/** Batch ordinary independent purchases. Joint lots need exact physical receipts. */
export function gearTraversal(groups: AuctionEffectGroup[][], budget: number,
    cheapest: (g: AuctionEffectGroup) => AuctionGearOption) {
  const api = kernel();
  if (!api || !groups.length || groups.length > 16) return;
  const lots = new Map<number, number>();
  const input = new Float64Array(1 + groups.reduce((n,axis) => n + 1 + 2 * axis.length, 0));
  let i = 0;
  input[i++] = budget;
  for (const axis of groups) {
    input[i++] = axis.length + 1;
    for (const group of axis) {
      const offer = cheapest(group);
      const item = offer.candidate.itemId;
      if (!Number.isSafeInteger(item) || item <= 0) return;
      const seen = new Set<number>();
      for (const option of group.options) {
        const id = option.auctionId;
        if (option.candidate.itemId !== item || seen.has(id) || (lots.has(id) && lots.get(id) !== item)) return;
        seen.add(id);
        lots.set(id, item);
      }
      input[i++] = offer.costCopper;
      input[i++] = item;
    }
  }
  const width = groups.length + 1;
  let batch: Float64Array = new Float64Array(0), offset = 0;
  function matches(cursor: number[]) {
    return offset < batch.length && cursor.every((choice,j) => choice === batch[offset + j + 1]);
  }
  return {
    decision(cursor: number[]) {
      if (!matches(cursor)) {
        batch = run(api, 2, input, cursor, 128 * width);
        offset = 0;
        if (!matches(cursor)) throw new Error("gear_core_cursor");
      }
      return batch[offset];
    },
    // The host may skip a different branch after an equipment conflict or
    // proof. Discard speculation and restart at the exact persisted cursor.
    advance(cursor: number[], axis: number) {
      if (!matches(cursor) || axis !== (batch[offset] >= 0 ? batch[offset] : cursor.length - 1)) return false;
      offset += width;
      if (offset >= batch.length) return false;
      for (let j = 0; j < cursor.length; j++) cursor[j] = batch[offset + j + 1];
      return true;
    },
  };
}
