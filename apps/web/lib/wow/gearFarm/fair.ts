/** Preserve the caller's ranking within each bucket. First cover as many
 * distinct sources AND slots as possible, then rotate through their pairs. */
export function fairFarmOrder<T>(items: readonly T[], source: (i:T)=>string, slot: (i:T)=>string, limit:number) {
  const sources = new Map<string,number>(), slots = new Map<string,number>();
  const buckets = new Map<string,{s:string; k:string; rows:T[]; next:number}>();
  for (const item of items) {
    const s = source(item), k = slot(item), key = JSON.stringify([s,k]);
    const bucket = buckets.get(key) ?? { s,k,rows:[],next:0 };
    bucket.rows.push(item);
    buckets.set(key,bucket);
  }
  const result:T[] = [];
  while (result.length < limit && buckets.size) {
    let pick: string | undefined, best = Infinity;
    for (const [key, b] of buckets) {
      const bySource = sources.get(b.s) ?? 0, bySlot = slots.get(b.k) ?? 0;
      const score = (bySource ? 2 : 0) + (bySlot ? 1 : 0) +
        (b.next * 4 + bySource + bySlot) / (8 * items.length);
      if (score < best) { best = score; pick = key; }
    }
    const b = buckets.get(pick!)!;
    result.push(b.rows[b.next++]);
    if (b.next === b.rows.length) buckets.delete(pick!);
    sources.set(b.s,(sources.get(b.s) ?? 0)+1);
    slots.set(b.k,(slots.get(b.k) ?? 0)+1);
  }
  return result;
}
