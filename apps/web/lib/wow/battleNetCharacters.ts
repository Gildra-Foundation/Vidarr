import "server-only";
import { createHash } from "node:crypto";
export const BATTLE_NET_REGIONS = ["eu", "us", "kr", "tw"] as const;
export type BattleNetRegion = (typeof BATTLE_NET_REGIONS)[number];

export type BattleNetCharacter = {
  id: number;
  name: string;
  level: number;
  realm: { id: number; name: string; slug: string };
  playableClass: { id: number; name: string };
  playableRace: { id: number; name: string };
  faction: { type: string; name: string };
  gender?: { type: string; name: string };
  region: BattleNetRegion;
  accountId: number;
  specialization?: string;
  itemLevel?: number;
  armoryUrl: string;
};

type ApiCharacter = {
  id: number;
  name: string;
  level: number;
  realm: { id: number; name: string; slug: string };
  active_spec?: { name: string };
  equipped_item_level?: number;
  playable_class: { id: number; name: string };
  playable_race: { id: number; name: string };
  faction: { type: string; name: string };
  gender?: { type: string; name: string };
};

type ProfileResponse = {
  wow_accounts?: Array<{ id: number; characters?: ApiCharacter[] }>;
};

const supportedRegions = new Set<string>(BATTLE_NET_REGIONS);

export function isBattleNetRegion(value: string): value is BattleNetRegion {
  return supportedRegions.has(value);
}

export function getBattleNetPreferredRegion(): BattleNetRegion {
  const configuredRegion = (process.env.BATTLENET_REGION ?? "eu").toLowerCase();
  return isBattleNetRegion(configuredRegion) ? configuredRegion : "eu";
}

export class BattleNetProfileError extends Error {
  readonly status: number;
  readonly attempts: Array<{ region: BattleNetRegion; status: number }>;

  constructor(status: number, attempts: Array<{ region: BattleNetRegion; status: number }>) {
    super(`Battle.net Profile API returned ${status} in every available region`);
    this.status = status;
    this.attempts = attempts;
  }
}

// The roster, a character page and its API calls each ask Blizzard for the same
// account list within seconds; a short per-token memory saves that round trip
// (Blizzard answers the profile list in 0.3–1 s). Keyed by a token hash, so the
// token itself is never kept, and a sign-in with a new token starts fresh.
const ROSTER_TTL_MS = 60_000;
const ROSTER_CACHE_LIMIT = 500;
const rosterCache = new Map<string, { expires: number; characters: BattleNetCharacter[] }>();

// Only requests without a caller-owned signal share a lookup. Cancelling one
// page must never cause another page to lose its account data.
const pendingRosters = new Map<string, Promise<BattleNetCharacter[]>>();

function rosterKey(accessToken: string, locale: string, onlyRegion?: BattleNetRegion) {
  return `${createHash("sha256").update(accessToken).digest("base64url")}:${locale}:${onlyRegion ?? "*"}`;
}

export async function getBattleNetCharacters(accessToken: string, locale: "en" | "ru", onlyRegion?: BattleNetRegion, signal?: AbortSignal, options?: { cache?: "default" | "no-store" | "reload" }): Promise<BattleNetCharacter[]> {
  signal?.throwIfAborted();
  // Authorization checks must use a fresh roster without changing the UI cache.
  if (options?.cache === "no-store") return fetchBattleNetCharacters(accessToken, locale, onlyRegion, signal);
  const key = rosterKey(accessToken, locale, onlyRegion);
  const cached = rosterCache.get(key);
  if (options?.cache !== "reload" && cached && cached.expires > Date.now()) return [...cached.characters];
  if (!signal) {
    const pending = pendingRosters.get(key);
    if (pending) return [...await pending];
  }
  const lookup = fetchBattleNetCharacters(accessToken, locale, onlyRegion, signal);
  const share = !signal && pendingRosters.size < ROSTER_CACHE_LIMIT;
  if (share) pendingRosters.set(key, lookup);
  let characters: BattleNetCharacter[];
  try {
    characters = await lookup;
  } finally {
    if (share) pendingRosters.delete(key);
  }
  if (rosterCache.size >= ROSTER_CACHE_LIMIT) {
    const now = Date.now();
    for (const [entry, value] of rosterCache) if (value.expires <= now) rosterCache.delete(entry);
    if (rosterCache.size >= ROSTER_CACHE_LIMIT) rosterCache.delete(rosterCache.keys().next().value!);
  }
  rosterCache.set(key, { expires: Date.now() + ROSTER_TTL_MS, characters: [...characters] });
  return characters;
}

async function fetchBattleNetCharacters(accessToken: string, locale: "en" | "ru", onlyRegion?: BattleNetRegion, signal?: AbortSignal): Promise<BattleNetCharacter[]> {
  const preferred = getBattleNetPreferredRegion();
  const regions: BattleNetRegion[] = onlyRegion
    ? [onlyRegion]
    : [preferred, ...BATTLE_NET_REGIONS.filter((region) => region !== preferred)];
  const attempts = await Promise.all(regions.map(async (region) => {
    const apiLocale = locale === "ru" && region === "eu" ? "ru_RU" : region === "us" ? "en_US" : region === "kr" ? "ko_KR" : region === "tw" ? "zh_TW" : "en_GB";
    const url = new URL(`https://${region}.api.blizzard.com/profile/user/wow`);
    url.searchParams.set("namespace", `profile-${region}`);
    url.searchParams.set("locale", apiLocale);
    try {
      const response = await fetch(url, {
        headers: { Authorization: `Bearer ${accessToken}` },
        cache: "no-store",
        signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(15_000)]) : AbortSignal.timeout(15_000),
      });
      if (!response.ok) return { region, status: response.status, profile: null };
      return { region, status: response.status, profile: await response.json() as ProfileResponse };
    } catch {
      signal?.throwIfAborted();
      return { region, status: 503, profile: null };
    }
  }));
  const successful = attempts.filter((attempt) => attempt.profile !== null);
  if (!successful.length) {
    const statuses = attempts.map((attempt) => attempt.status);
    const status = statuses.includes(429) ? 429 : statuses.includes(403) ? 403 : statuses.includes(401) ? 401 : statuses.find((value) => value >= 500) ?? statuses[0] ?? 503;
    throw new BattleNetProfileError(status, attempts.map(({ region, status: attemptStatus }) => ({ region, status: attemptStatus })));
  }

  const characters = successful.flatMap(({ profile, region }) => (profile?.wow_accounts ?? [])
    .flatMap((account) => (account.characters ?? []).map((character) => ({
      id: character.id,
      name: character.name,
      level: character.level,
      realm: character.realm,
      playableClass: character.playable_class,
      playableRace: character.playable_race,
      specialization: character.active_spec?.name,
      itemLevel: character.equipped_item_level,
      faction: character.faction,
      gender: character.gender,
      region,
      accountId: account.id,
      armoryUrl: `https://worldofwarcraft.blizzard.com/${region === "us" ? "en-us" : locale === "ru" ? "ru-ru" : "en-gb"}/character/${region}/${character.realm.slug}/${encodeURIComponent(character.name.toLowerCase())}`,
    })))
  );
  if (!characters.length && successful.length < attempts.length) {
    const failed = attempts.filter((attempt) => attempt.profile === null);
    const statuses = failed.map((attempt) => attempt.status);
    const status = statuses.includes(429) ? 429 : statuses.includes(403) ? 403 : statuses.includes(401) ? 401 : statuses.find((value) => value >= 500) ?? statuses[0] ?? 503;
    throw new BattleNetProfileError(status, failed.map(({ region, status: attemptStatus }) => ({ region, status: attemptStatus })));
  }
  return characters.sort((a, b) => b.level - a.level || a.name.localeCompare(b.name, locale === "ru" ? "ru-RU" : "en-US"));
}

export async function getBattleNetCharacterBySlug(accessToken: string, locale: "en" | "ru", slug: string, signal?: AbortSignal, options?: { cache?: "default" | "no-store" }): Promise<BattleNetCharacter | undefined> {
  const requested = decodeURIComponent(slug).toLowerCase();
  const requestedRegion = requested.split("--", 1)[0];
  const characters = await getBattleNetCharacters(
    accessToken,
    locale,
    isBattleNetRegion(requestedRegion) ? requestedRegion : undefined,
    signal,
    options,
  );
  return characters.find((character) =>
    `${character.region}--${character.realm.slug}--${character.name.toLowerCase()}` === requested,
  );
}
