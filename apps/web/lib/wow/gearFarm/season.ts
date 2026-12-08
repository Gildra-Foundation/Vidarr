import "server-only";
import { createHash } from "node:crypto";

// Only public static tables are requested. No profile, item selection or
// Blizzard authorization header ever leaves the application for this feed.
type Encounter = { id: number; itemSequenceLevel?: number };
type Instance = { id: number; encounters: Encounter[] };
type Source = { instanceId: number; encounterId: number; veryRare?: boolean };
type Item = { id: number; itemClass: number; itemSubClass: number; inventoryType: number;
  specs?: number[]; stats?: {id:number; alloc:number}[];
  sources?: Source[]; bonusLists?: number[]; contains?: number[]; allowableClasses?: number[]; itemSetId?: number; slotItemSequenceOffsets?: Record<string, number> };
type Bonus = { id: number; itemLevel?: { amount: number; squishEra: number };
  upgrade?: Rank; dropLevelCurve?: { curveId: number; offset: number; squishEra: number } };
type Rank = { currency?:{id:number;amount:number}; group: number; level: number; bonusId: number; itemLevel: number; seasonId: number };
type Curve = { points: { playerLevel: number; itemLevel: number }[] };
type Manifest = { environment: string; game: string; wowBuild: string; contentHash: string };
export type FarmSeason = {
  build: string; hash: string; instances: Map<number, Instance>; items: Map<number, Item>;
  bonuses: Record<number, Bonus>; tracks: Record<number, Rank[]>; curves: Record<number, Curve>;
};

export function validateFarmManifest(meta: Manifest) {
  if (meta?.environment !== "live" || meta.game !== "modern" || !/^12\.1\.[57]\.\d{5,6}$/.test(meta.wowBuild) ||
    !/^[a-f0-9]{32}$/.test(meta.contentHash)) throw new Error("farm_rules_update_required");
  return meta;
}

async function readTable<T>(version: string, name: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(`https://www.raidbots.com/static/data/${version}/${name}.json`, {
    signal, redirect: "error", cache: "no-store",
  });
  if (!response.ok || !response.body) throw new Error("farm_sources_unavailable");
  const reader = response.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > 4 * 1024 * 1024) { await reader.cancel(); throw new Error("invalid_farm_sources"); }
    chunks.push(value);
  }
  return JSON.parse(Buffer.concat(chunks).toString());
}

let cache: { expires: number; data: FarmSeason } | undefined;
let pending: Promise<FarmSeason> | undefined;
async function refresh() {
  const signal = AbortSignal.timeout(20_000);
  const meta = validateFarmManifest(await readTable<Manifest>("live", "metadata", signal));
  const table = <T>(name: string) => readTable<T>(meta.contentHash, name, signal);
  const [seasons, instances, items, bonuses, tracks, curves] = await Promise.all([
    table<{ id: number; active?: boolean }[]>("seasons"), table<Instance[]>("instances"),
    table<Item[]>("encounter-items"), table<Record<number, Bonus>>("bonuses"),
    table<Record<number, Rank[]>>("bonus-upgrade-sets"), table<Record<number, Curve>>("item-curves"),
  ]);
  if (seasons.filter(s => s.active).length !== 1 || !seasons.some(s => s.id === 37 && s.active) ||
      ![-32, -1, 1317, 1320].every(id => instances.some(i => i.id === id && i.encounters.length)) ||
      !items.some(i => i.id === 251098) || ![615, 616, 617, 618].every(id => tracks[id]?.length >= 6) ||
      bonuses[13660]?.dropLevelCurve?.curveId !== 109508 || !curves[109508]?.points.length) {
    throw new Error("farm_rules_update_required");
  }
  const hash = createHash("sha256").update(JSON.stringify([meta, seasons, instances, items, bonuses, tracks, curves])).digest("hex");
  const data = { build: meta.wowBuild, hash, instances: new Map(instances.map(i => [i.id, i])),
    items: new Map(items.map(i => [i.id, i])), bonuses, tracks, curves };
  cache = { data, expires: Date.now() + 30 * 60_000 };
  return data;
}

// Atomically replace all tables together. Failed refreshes can be retried
// immediately and never authorize the use of an expired season.
export async function getFarmSeason(signal: AbortSignal) {
  signal.throwIfAborted();
  if (cache && cache.expires > Date.now()) return cache.data;
  pending ??= refresh().finally(() => { pending = undefined; });
  const result = await pending;
  signal.throwIfAborted();
  return result;
}
