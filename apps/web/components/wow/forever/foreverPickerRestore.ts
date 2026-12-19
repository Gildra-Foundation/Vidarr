import { foreverWireSlots } from "@/lib/wow/gear/slots";

type Search = {
  id: string;
  source?: string;
  locations?: string[];
  slots?: number[];
};

type Reference = { id: string; slots: number[] };
const storageKey = (slug: string) => "forever:finder:v1:" + slug;

export function validSlots(values: unknown): values is number[] {
  return Array.isArray(values) && values.length > 0 && values.length <= foreverWireSlots.length &&
    values.every(i => Number.isInteger(i) && i >= 0 && i < foreverWireSlots.length) &&
    new Set(values).size === values.length;
}

// Queued jobs have no search metadata until the first worker checkpoint.
// Keep only a tab-local pointer and slot indices. The server verifies ownership on every read.
export function rememberSearch(slug: string, id: string, slots: number[], heroKey?:string) {
  try {
    const value = JSON.stringify({ id, slots });
    sessionStorage.setItem(storageKey(heroKey ?? "latest"), value);
    if (slug) sessionStorage.setItem(storageKey(slug), value);
  }
  catch { /* The owner's latest search still works without browser storage. */ }
}

function reference(slug: string): Reference | undefined {
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey(slug)) ?? "null");
    if (typeof saved?.id === "string" && /^[a-f0-9]{32}$/.test(saved.id) && validSlots(saved.slots)) return saved;
  } catch { /* Blocked or corrupt storage. */ }
}

export async function restoreSearch<T extends Search>(
  latest: string | undefined, guide: string | null, read: (id: string) => Promise<T | null>, heroKey?:string,
) {
  const saved = reference(heroKey ?? guide ?? "latest");
  if (heroKey) latest = saved?.id;
  if (!latest) return;
  for (const id of new Set([latest, guide ? saved?.id : undefined])) {
    if (!id) continue;
    const job = await read(id);
    if (!job || job.id !== id) continue;
    const local = saved?.id === id ? saved : undefined;
    if (guide) {
      const match = (job.source === "loot" || job.source === "combined") && job.locations?.includes(guide);
      if (!match && (job.source || !local)) continue;
    }
    return { job, slots: validSlots(job.slots) ? job.slots : local?.slots };
  }
}
