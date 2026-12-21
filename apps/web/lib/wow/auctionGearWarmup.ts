import { conflictsWithRetailBuild } from "./gear/retailTalents";
import "server-only";
import { getCharacterAuctionMarket } from "./auctionMarketProvider";
import { auctionApplicationToken, prepareRegionalPrices } from "./auctionBrowserData";
import { getBattleNetCharacterBySlug } from "./battleNetCharacters";
import { getBattleNetSimulationSnapshot } from "./battleNetCharacterDetails";
import { talentSpecThemes } from "@/lib/talentSpecThemes";
import { parseAuctionGearEncounter, type AuctionGearEncounter } from "./auctionGearScenarios";

type Lease = { owner: string; scope: string; consumers: Set<string>; cancel: AbortController; result: Promise<boolean> };
export function idleCalibrator() {
  let current: Lease | undefined;
  let next = 0;
  function cancel(owner: string, id: string) {
    if (current?.owner === owner && current.consumers.delete(id) && !current.consumers.size) current.cancel.abort();
  }
  async function prepare(owner: string, id: string, scope: string, signal: AbortSignal,
    work: (signal: AbortSignal) => Promise<boolean>) {
    if (signal.aborted) return false;
    if (current) {
      if (current.scope !== scope || current.owner !== owner || current.consumers.size >= 4 ||
          current.cancel.signal.aborted || current.consumers.has(id)) return false;
      current.consumers.add(id);
    } else {
      if (Date.now() < next) return false;
      next = Date.now() + 15_000;
      const controller = new AbortController();
      const request = AbortSignal.any([controller.signal, AbortSignal.timeout(20_000)]);
      const result = Promise.resolve().then(() => work(request)).catch(() => false).finally(() => { current = undefined; });
      current = { owner, scope, result, cancel: controller, consumers: new Set([id]) };
    }
    const leave = () => cancel(owner, id);
    signal.addEventListener("abort", leave, { once: true });
    try { return await current.result; }
    finally { signal.removeEventListener("abort", leave); }
  }
  return { prepare, cancel };
}

const idle = idleCalibrator();
const token = (x: unknown): x is string => typeof x === "string" && /^[a-f0-9]{32}$/.test(x);
export async function prepareAuctionWeights(user: { id: string; token: string }, body: Record<string, unknown>,
  signal: AbortSignal, busy: () => boolean) {
  if ("cancelCalibration" in body) {
    if (Object.keys(body).length !== 1 || !token(body.cancelCalibration)) throw new Error("invalid_plan_request");
    idle.cancel(user.id, body.cancelCalibration);
    return false;
  }
  const { precalibrate, characterSlug, locale } = body;
  if (!token(precalibrate) || typeof characterSlug !== "string" || !characterSlug || characterSlug.length > 180 ||
      (locale !== "ru" && locale !== "en") || Object.keys(body).some(k =>
        !["precalibrate", "characterSlug", "locale", "scenario", "combatPolicy", "fightLengthSeconds", "targets"].includes(k)))
    throw new Error("invalid_plan_request");
  const encounter = parseAuctionGearEncounter(body);
  if (busy()) return false;
  return idle.prepare(user.id, precalibrate, JSON.stringify([characterSlug, locale, encounter]), signal, async s => {
    const worker = (process.env.ROTATION_WORKER_URL ?? "http://127.0.0.1:58082").replace(/\/$/, "");
    const health = await fetch(worker + "/healthz", { cache: "no-store", signal: s });
    await health.body?.cancel();
    if (!health.ok || health.headers.get("x-gildra-auction-prepare") !== "1" || busy()) return false;
    const character = await getBattleNetCharacterBySlug(user.token, locale, characterSlug, s);
    if (!character) return false;
    // The public loaders coalesce with a search that overtakes calibration.
    // Keep the large downloads sequential, independent of the combat lease.
    void auctionApplicationToken()
      .then(auth => getCharacterAuctionMarket(character, auth, { signal: s }))
      .then(() => !s.aborted && !busy() ? prepareRegionalPrices(character.region) : undefined)
      .catch(() => {});
    const armory = await getBattleNetSimulationSnapshot(user.token, character, s, { professions: true });
    const theme = talentSpecThemes.find(t => t.classId === character.playableClass.id && t.specId === armory.activeSpecializationId);
    if (conflictsWithRetailBuild(encounter.combatPolicy, armory.activeTalentLoadout)) return false;
    if (!theme || (encounter.combatPolicy && theme.slug!==encounter.combatPolicy.spec) || !["melee", "ranged"].includes(theme.role) || busy()) return false;
    return warmNativeBaseline(worker, user.id, theme.slug, encounter, armory, s);
  });
}

export async function warmNativeBaseline(worker: string, owner: string, spec: string, encounter: AuctionGearEncounter,
  armory: Awaited<ReturnType<typeof getBattleNetSimulationSnapshot>>, signal: AbortSignal) {
  const { profile, specializations, equipment, activeTalentLoadout } = armory;
  const response = await fetch(worker + "/v1/wow/rotation/simulations", {
    method: "POST", cache: "no-store", signal,
    headers: { "Content-Type": "application/json", "X-Gildra-Auction-Search": "1", "X-Gildra-Auction-Owner": owner,
      "X-Gildra-Auction-Weights": "1", "X-Gildra-Auction-Prepare": "1" },
    body: JSON.stringify({ spec, ...encounter, actionListMode: encounter.combatPolicy ? "gear-policy" : "native", talentLoadout: activeTalentLoadout,
      armory: { profile, specializations, equipment }, precision: "auction-candidate" }),
  });
  await response.body?.cancel();
  return response.status === 204 && response.headers.get("x-gildra-auction-ready") === "1";
}
