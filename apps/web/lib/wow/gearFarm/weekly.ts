import type { BattleNetCharacter } from "../battleNetCharacters";
import type { FarmRaidDifficulty } from "./types";

type Period = { id: number; start_timestamp: number; end_timestamp: number };
type History = { character: { id: number }; expansions: { instances: { instance: { id: number }; modes: {
  difficulty: { type: string }; progress: { encounters: { encounter: { id: number }; last_kill_timestamp: number }[] };
}[] }[] }[] };

export function weeklyRaidKills(history: History, period: Period, characterId: number, difficulty: FarmRaidDifficulty, now: number) {
  const {start_timestamp: start, end_timestamp: end} = period;
  if (history.character.id !== characterId || !Number.isSafeInteger(start) || !Number.isSafeInteger(end) ||
      start > now || end < now || Math.abs(end - start - 604800000) > 7200000) throw new Error("unverified_period");
  const mode = difficulty === "raid-finder" ? "LFR" : difficulty.toUpperCase();
  const raid = history.expansions.flatMap(e => e.instances).find(i => i.instance.id === 1320);
  if (!raid) throw new Error("missing_history");
  const rows = raid.modes.find(m => m.difficulty.type === mode)?.progress.encounters ?? [];
  const killed = rows.filter(e => Number.isSafeInteger(e.last_kill_timestamp) && e.last_kill_timestamp >= start &&
    e.last_kill_timestamp <= now).map(e => e.encounter.id);
  return { killed, resetAt: new Date(end + 1000).toISOString() };
}

export function vaultWeek(period:Period,now:number) {
  const {start_timestamp:start,end_timestamp:end}=period;
  if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start>now||end<now||Math.abs(end-start-604800000)>7200000)
    throw new Error("unverified_period");
  return {killed:[] as number[],startAt:start,resetAt:new Date(end+1000).toISOString()};
}

export async function readRaidWeek(c: BattleNetCharacter, difficulty: FarmRaidDifficulty, token: string, signal: AbortSignal,periodOnly=false) {
  const get = async (path: string, ns = "dynamic") => {
    const response = await fetch(`https://${c.region}.api.blizzard.com/${path}?namespace=${ns}-${c.region}&locale=en_GB`, {
      headers: { Authorization: "Bearer " + token }, cache: "no-store", redirect: "error",
      signal: AbortSignal.any([signal, AbortSignal.timeout(6000)]),
    });
    if (!response.ok) throw new Error("history_unavailable");
    return response.json();
  };
  try {
    const periods = "data/wow/mythic-keystone/period/";
    const [history, index] = await Promise.all([
      periodOnly?undefined:get(`profile/wow/character/${encodeURIComponent(c.realm.slug)}/${encodeURIComponent(c.name.toLowerCase())}/encounters/raids`, "profile"),
      get(periods + "index"),
    ]);
    const id = index.current_period.id;
    if (!Number.isSafeInteger(id)) throw new Error("invalid_period");
    const period = await get(periods + id);
    if (period.id !== id) throw new Error("invalid_period");
    if(periodOnly)return vaultWeek(period,Date.now());
    return weeklyRaidKills(history, period, c.id, difficulty, Date.now());
  } catch {
    signal.throwIfAborted();
    return { killed: [] as number[], resetAt: undefined };
  }
}
