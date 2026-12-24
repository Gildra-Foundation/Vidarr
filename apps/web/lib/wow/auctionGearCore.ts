import type { Enhancement } from "./auctionGearEnhancementOptimizer";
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
  if (!path) throw new Error("gear_core_required");
  if (loaded) return loaded;
  // Only the Node server owns the module. Never trace a player-supplied path.
  const bytes = process.getBuiltinModule("node:fs").readFileSync(path);
  const instance = new WebAssembly.Instance(new WebAssembly.Module(new Uint8Array(bytes)));
  const api = instance.exports as unknown as Kernel;
  if (api.gear_version() !== 2) throw new Error("gear_core_version");
  loaded = api;
  return api;
}

// Keep up to four immutable price tables in the server's WASM instance.
// The key is private to one traversal. A new snapshot, even at the same price,
// cannot pick up another job's table. No player or job objects are retained.
const tables = new Map<Float64Array, { ptr: number; size: number }>();
export const maxTableCells = 131_072; // at most 4 MiB reserved across four jobs
// Only synchronous calls can borrow scratch space. It holds no live views or
// references to an input after return. Re-entrant/large calls use a private buffer.
let scratch = 0;
const scratchCells = 4096;
export function gearNumbers(op: number, input: Float64Array, args: readonly number[], capacity: number) {
  return run(kernel(), op, input, args, capacity);
}

export const numericField = (value: number) => typeof value === "number" ? value : NaN;
export function symbols<T>() {
  const values = new Map<T, number>();
  return (key: T) => {
    let code = values.get(key);
    if (code === undefined) { code = values.size; values.set(key,code); }
    return code;
  };
}

function run(api: Kernel, op: number, input: Float64Array, cursor: readonly number[], capacity: number) {
  const size = input.length + cursor.length + capacity;
  const retain = (op === 29 || op === 89 || op === 24 || op === 54 || op === 60 || op === 63 || op === 64 || op === 65 || op === 32 || op === 85 || op === 87 || op === 37) && size <= maxTableCells;
  const existing = retain ? tables.get(input) : undefined;
  if (existing && existing.size !== size) throw new Error("gear_core_capacity");
  if (existing) tables.delete(input);
  else if (retain && tables.size >= 4) {
    const [key, oldest] = tables.entries().next().value!;
    tables.delete(key);
    api.gear_free(oldest.ptr, oldest.size);
  }
  const borrow = !retain && size <= scratchCells;
  const ptr = borrow ? scratch || api.gear_alloc(scratchCells) : existing?.ptr ?? api.gear_alloc(size);
  if (borrow) scratch = 0;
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
  } finally {
    if (borrow && !scratch) scratch = ptr;
    else if (!stored) api.gear_free(ptr, borrow ? scratchCells : existing?.size ?? size);
  }
}

/** Order equal scores by discovery order, including repair pairs in canonical order. */
export function rankGear<T>(entries: T[], score: (entry: T) => number, priority?: (entry: T) => number) {
  if (entries.length < 2) return entries;
  const api = kernel();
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
export function gearTraversal(groups: AuctionEffectGroup[][], budget: number) {
  const api = kernel();
  if (!groups.length || groups.length > 16) throw new Error("invalid_equipment_slots");
  const widths: number[] = [];
  let size = 0;
  for (const axis of groups) for (const group of axis) {
    widths.push(group.options.length);
    size += 4 * group.options.length;
    if (group.options.length > 1) for (const o of group.options) size += o.id?.length ?? 0;
  }
  const rows = new Float64Array(size);
  let p = 0;
  for (const axis of groups) for (const group of axis) for (const o of group.options) {
    // A single receipt cannot tie. Keep the full UTF-16 ordering for alternatives.
    const id = group.options.length > 1 ? o.id ?? "" : "";
    rows[p++] = numericField(o.candidate.itemId);
    rows[p++] = numericField(o.auctionId);
    rows[p++] = numericField(o.costCopper);
    rows[p++] = id.length;
    for (let j=0;j<id.length;j++) rows[p++] = id.charCodeAt(j);
  }
  const indices = run(api,28,rows,widths,widths.length*2);
  const cheapest: AuctionGearOption[] = [];
  const input = new Float64Array(1 + groups.length + indices.length);
  let i = 0, j = 0;
  input[i++] = budget;
  for (const axis of groups) {
    input[i++] = axis.length+1;
    for (const group of axis) {
      const offer = group.options[indices[j++]];
      cheapest.push(offer);
      input[i++] = offer.costCopper;
      input[i++] = indices[j++];
    }
  }
  let filtered: Float64Array | undefined;
  const width = groups.length + 2;
  let batch: Float64Array = new Float64Array(0), offset = 0;
  function matches(cursor: number[]) {
    return offset < batch.length && cursor.every((choice,j) => choice === batch[offset + j + 1]);
  }
  return {
    cheapest,
    configure(blocked: ReadonlySet<AuctionEffectGroup>, seeds: readonly number[][],
      mirrors?: {left:number;axis:number;leftRank:number[];rightRank:number[]}) {
      if (!blocked.size && !seeds.length && !mirrors) return;
      const keys = seeds.length ? run(api,88,Float64Array.from(seeds.flatMap(row=>[row.length,...row])),
        [groups.length],seeds.length*(groups.length+1)) : [];
      const ranks = mirrors ? [mirrors.left,mirrors.axis,
        ...Array.from({length:groups[mirrors.left].length+1},(_,i)=>mirrors.leftRank[i] ?? 0),
        ...Array.from({length:groups[mirrors.axis].length+1},(_,i)=>mirrors.rightRank[i] ?? 0)] : [-1,-1];
      filtered = new Float64Array(input.length+ranks.length+keys.length);
      filtered.set(input);
      if (blocked.size) {
        let cell = 1;
        for (const axis of groups) {
          cell++;
          for (const group of axis) {
            if (blocked.has(group)) filtered[cell+1] = -3;
            cell += 2;
          }
        }
      }
      filtered.set(ranks,input.length);
      filtered.set(keys,input.length+ranks.length);
      batch = new Float64Array(0);
    },
    cost(cursor: number[]) {
      if (!matches(cursor) || batch[offset] !== -1) throw new Error("gear_core_cursor");
      return batch[offset+width-1];
    },
    decision(cursor: number[]) {
      if (!matches(cursor)) {
        batch = run(api, filtered ? 89 : 29, filtered ?? input, cursor, 128 * width);
        offset = 0;
        if (!matches(cursor)) throw new Error("gear_core_cursor");
      }
      return batch[offset];
    },
    // The host may skip a different branch after an equipment conflict or
    // proof. Discard speculation and restart at the exact persisted cursor.
    advance(cursor: number[], axis: number) {
      const decision = batch[offset];
      if (!matches(cursor) || axis !== (decision <= -4 ? -4-decision : decision >= 0 ? decision : cursor.length - 1)) return false;
      offset += width;
      if (offset >= batch.length) return false;
      for (let j = 0; j < cursor.length; j++) cursor[j] = batch[offset + j + 1];
      return true;
    },
  };
}

/** Mixed-radix positions remain exact beyond the JS safe-integer range.
 * The wire representation of an ordinal is a sequence of decimal digits. */
export function gearDomain(radices: readonly number[]) {
  const shape = new Float64Array(radices);
  const decimal = (args: number[]) => gearNumbers(27,shape,args,10*shape.length+1).join("");
  const count = decimal([0]);
  return {
    count,
    skipLowDigits(at: bigint, axis: number) {
      // The optimizer uses the opposite axis order from the equipment walk.
      return BigInt(decimal([6,axis,...Array.from(at.toString(),Number)]));
    },
    ordinal(cursor: readonly number[]) { return decimal([2,0,...cursor]); },
    remaining(cursor: readonly number[],axis: number) { return BigInt(decimal([3,axis,...cursor])); },
    marketPosition(at: bigint) {
      if (at < 0n || at >= BigInt(count)) throw new Error("invalid_search_checkpoint");
      return Array.from(gearNumbers(27,shape,[8,...Array.from(at.toString(),Number)],shape.length));
    },
    position(text: string, lowFirst = false) {
      if (!/^(0|[1-9]\d*)$/.test(text) || text.length > count.length ||
          text.length === count.length && text >= count) throw new Error("invalid_search_checkpoint");
      return Array.from(gearNumbers(27,shape,[lowFirst ? 7 : 1,...Array.from(text,Number)],shape.length));
    },
    advance(cursor: number[],axis: number, preserveTerminalSuffix = false) {
      const row = gearNumbers(27,shape,[preserveTerminalSuffix ? 5 : 4,axis,...cursor],shape.length+1);
      for (let i=0;i<cursor.length;i++) cursor[i] = row[i+1];
      return !!row[0];
    },
  };
}

type Receipt = { simulation:{dps:number}; configuration:{key:string; totalCopper:number|null} };
const ranking = {dps:0,value:2,lower:6,upper:7} as const;

/** The native score determines whether a locale key tiebreaker is needed. */
export function gearReceiptRank(a:Receipt,b:Receipt|undefined,mode:keyof typeof ranking,base = 0,error = 0) {
  const values = Float64Array.of(ranking[mode],a.simulation.dps,a.configuration.totalCopper ?? -1,
    b?.simulation.dps ?? 0,b?.configuration.totalCopper ?? -1,base,error,0,0);
  const score=gearNumbers(33,values,[],1)[0];
  return score || !b ? score : a.configuration.key.localeCompare(b.configuration.key);
}

/** One validation per input page. Multi-item receipts still use joint billing. */
export function gearOffers(options:AuctionGearOption[],slots:readonly string[],specId:number,budget:number,enhanced=false) {
  const ids=symbols<string>();
  const input=new Float64Array(10*options.length);
  let p=0;
  for (const o of options) {
    const c=o.candidate;
    input[p++]=ids(o.id);
    input[p++]=numericField(o.auctionId);
    input[p++]=numericField(o.costCopper);
    input[p++]=numericField(o.quantity);
    input[p++]=slots.indexOf(c.slotType);
    input[p++]=Number(!!c.eligible);
    input[p++]=Number(!!c.variants?.some(v=>v.key===o.variantKey));
    input[p++]=numericField(c.compatibility?.specId);
    input[p++]=Number(o.costCopper);
    input[p++]=Number(typeof o.id==="string" && !!o.id);
  }
  const picked=gearNumbers(53,input,[budget,specId,Number(enhanced)],options.length);
  if (picked[0]<0) throw new Error("invalid_auction_selection");
  return Array.from(picked,i=>options[i]);
}

/** Keep all original positions in the input so Rust can rule out using
 * shared stock or a unique-equipped scroll as a cheaper witness. */
export function enchantPairTable(axes: {socket: number | null; retained: boolean; enhancement: Enhancement | null}[][],
  cost: (sku: number, quantity: number) => number | null, ratingOf?: (id:number)=>number | undefined) {
  function secondUnit(sku: number) {
    // An optional pair exceeding the supported budget is never a witness.
    try { return cost(sku,2) ?? NaN; }
    catch (error) {
      if (error instanceof Error && error.message === "invalid_budget") return NaN;
      throw error;
    }
  }
  const data = new Float64Array(axes.reduce((size,axis)=>size+axis.length*7,0));
  let p = 0;
  for (const [index,axis] of axes.entries()) for (const choice of axis) {
    const e = choice.enhancement;
    const sku = e?.consumableItemId ?? 0;
    const flags = Number(choice.retained) | (e?.uniqueEquipped ? 2 : 0) | (e?.profession || e?.category ? 4 : 0)
      | (choice.socket !== null ? 8 : 0);
    const rating = ratingOf && !flags ? ratingOf(e?.simulationId ?? 0) : undefined;
    data[p++] = index;
    data[p++] = e?.simulationId ?? 0;
    data[p++] = sku;
    data[p++] = flags;
    data[p++] = sku && !flags ? cost(sku,1) ?? NaN : 0;
    data[p++] = sku && rating !== undefined ? secondUnit(sku) : NaN;
    data[p++] = rating ?? NaN;
  }
  return data;
}

/** One native transition returns references to the original stored receipts.
 * Only Node collation crosses the boundary, never the serialized loadouts. */
export function gearReceiptLeaders<T extends Receipt & {simulation:{dpsError:number}}>(
  candidate:T, prior:(T|undefined)[], finalists:T[], base:number, error:number, value:boolean,
  exact:boolean, endpoints:boolean, limit:number) {
  const receipts = [candidate,...prior,...finalists];
  const keys = [...new Set(receipts.flatMap(r=>r ? [r.configuration.key] : []))].sort((a,b)=>a.localeCompare(b));
  const rows = new Float64Array(3*receipts.length);
  let p = 0;
  for (const r of receipts) {
    rows[p++] = r?.simulation.dps ?? 0;
    rows[p++] = r?.configuration.totalCopper ?? -1;
    rows[p++] = r ? keys.indexOf(r.configuration.key) : -1;
  }
  const ranks = gearNumbers(67,rows,[base,error,Number(value),Number(exact),Number(endpoints),limit,candidate.simulation.dpsError],8+limit);
  return {leaders:Array.from(ranks.subarray(0,8),i=>receipts[i]),finalists:Array.from(ranks.subarray(8),i=>receipts[i]!)};
}

type PublicOffers = readonly import("./auctionMarket").AuctionOffer[];
const marketState = globalThis as typeof globalThis & { __gearRows?: WeakMap<PublicOffers, Float64Array> };
const readyMarkets = marketState.__gearRows ??= new WeakMap<PublicOffers, Float64Array>();

/** Only immutable public provider rows qualify. Private checkpoints use the cold path. */
export function prepareGearMarket(offers: PublicOffers) {
  if (readyMarkets.has(offers)) return;
  const groups = gearMarketIndex(offers, Number.MAX_SAFE_INTEGER);
  const rows = new Float64Array(3 * offers.length);
  for (let i=0;i<offers.length;i++) {
    rows[3*i] = offers[i].buyoutCopper;
    rows[3*i+1] = offers[i].itemId;
    rows[3*i+2] = groups[i+1];
  }
  readyMarkets.set(offers, rows);
}

/** One descriptor per physical offer. Invalid modifier shapes use an
 * unknown modifier so Rust can account for them without admitting them. */
export function gearMarketIndex(offers: PublicOffers, budget:number) {
  const ready = readyMarkets.get(offers);
  if (ready) return gearNumbers(70,ready,[budget,offers.length,1],1+2*offers.length);
  let size = 5*offers.length;
  for (const {bonusIds,modifiers} of offers) {
    size += bonusIds.length + (Array.isArray(modifiers) && modifiers.length<=24 ? 2*modifiers.length : 2);
  }
  const data = new Float64Array(size);
  let p = 0;
  for (const {buyoutCopper,itemId,contextId,bonusIds,modifiers} of offers) {
    const valid = Array.isArray(modifiers) && modifiers.length<=24;
    data[p++] = numericField(buyoutCopper);
    data[p++] = numericField(itemId);
    data[p++] = numericField(contextId);
    data[p++] = bonusIds.length;
    data[p++] = valid ? modifiers.length : 1;
    for (const id of bonusIds) data[p++] = id;
    if (valid) for (const modifier of modifiers) {
      data[p++] = numericField(modifier?.type);
      data[p++] = numericField(modifier?.value);
    } else {
      data[p++] = NaN;
      data[p++] = NaN;
    }
  }
  return gearNumbers(70,data,[budget,offers.length],1+2*offers.length);
}

/** One four-coordinate rating vector and optional color per input row. */
export function gearRatingTotals(rows: number[]) {
  const values = gearNumbers(73,new Float64Array(rows),[],4+rows.length/5);
  return { ratings:Array.from(values.subarray(0,4)),descriptions:Array.from(values.subarray(4)) };
}
