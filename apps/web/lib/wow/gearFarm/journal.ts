import "server-only";
import bundle from "@/data/wow/gear-farm-rewards.json";
import { lookupGearEntities } from "../gearCandidateRepository";
import { boundedMap } from "../gear/boundedMap";
import { getFarmSeason, type FarmSeason } from "./season";
import type { FarmLoot } from "./repository";

type RecordRef = { id: number; name: string };
type Entry = RecordRef & { _links: { self: { href: string } } };
type Instance = Entry & { encounters: RecordRef[] };
type Boss = Entry & {
  instance: RecordRef;
  items: { id: number; item: RecordRef }[];
};
const { tables } = bundle;

// The Battle.net journal and static DB2 extraction have different build
// numbers. Require the exact relationship ID and both endpoints to agree,
// then independently check the seasonal source. Never join on item names.
export function journalPairs(
  instance: Instance,
  boss: Boss,
  season: FarmSeason,
) {
  if (
    boss.instance.id !== instance.id ||
    !instance.encounters.some((e) => e.id === boss.id) ||
    !tables.JournalEncounter.some(
      (row) => row.ID === boss.id && row.JournalInstanceID === instance.id,
    ) ||
    !season.instances
      .get(instance.id)
      ?.encounters.some((e) => e.id === boss.id) ||
    !Array.isArray(boss.items) ||
    boss.items.length > 120 ||
    !boss.name
  )
    return [];
  return boss.items.flatMap((entry) => {
    const itemId = entry.item.id;
    const link = tables.JournalEncounterItem.find(
      (row) =>
        row.ID === entry.id &&
        row.JournalEncounterID === boss.id &&
        row.ItemID === itemId,
    );
    if (
      !link ||
      link.DifficultyMask !== -1 ||
      link.Flags !== 0 ||
      link.FactionMask !== 255 ||
      link.WorldStateExpressionID !== 0 ||
      ![0, 37].includes(link.DisplaySeasonID)
    )
      return [];
    if (
      !season.items
        .get(itemId)
        ?.sources?.some(
          (s) => s.instanceId === instance.id && s.encounterId === boss.id,
        )
    )
      return [];
    return [
      {
        itemId,
        encounterId: boss.id,
        encounterName: boss.name,
        difficultyMask: link.DifficultyMask,
      },
    ];
  });
}

/** Only for an absent catalog instance. No identity, token or personal
 * responses in the shared catalog cache. Keep this path explicitly partial. */
export async function publishedJournalLoot(
  name: string,
  locale: "en" | "ru",
  region: string,
  token: string,
  signal: AbortSignal,
) {
  const local = tables.JournalInstance.find((i) => i.Name_lang === name);
  if (!local || !token || !["eu", "us", "kr", "tw"].includes(region)) return;
  const season = await getFarmSeason(signal);
  const patch = season.build.split(".").slice(0, 3).join(".");
  const origin = "https://" + region + ".api.blizzard.com";
  let namespace: string | undefined;
  async function get<T extends Entry>(
    kind: "journal-instance" | "journal-encounter",
    id: number,
  ): Promise<T> {
    if (!Number.isSafeInteger(id) || id < 1)
      throw new Error("invalid_farm_sources");
    const path = "/data/wow/" + kind + "/" + id;
    const url =
      origin +
      path +
      "?namespace=static-" +
      region +
      "&locale=" +
      (locale === "ru" ? "ru_RU" : "en_GB");
    const response = await fetch(url, {
      headers: { Authorization: "Bearer " + token },
      signal,
      cache: "no-store",
      redirect: "error",
    });
    if (!response.ok) throw new Error("farm_sources_unavailable");
    const row: T = await response.json();
    const self = new URL(row._links.self.href);
    const ns = self.searchParams.get("namespace");
    if (
      row.id !== id ||
      typeof row.name !== "string" ||
      !row.name ||
      self.origin !== origin ||
      self.pathname !== path ||
      !ns ||
      !/^static-12[.]1[.][57]_\d{5,6}-(eu|us|kr|tw)$/.test(ns) ||
      !ns.startsWith("static-" + patch + "_") ||
      !ns.endsWith("-" + region) ||
      (namespace && namespace !== ns)
    )
      throw new Error("invalid_farm_sources");
    namespace = ns;
    return row;
  }
  const instance = await get<Instance>("journal-instance", local.ID);
  if (
    !Array.isArray(instance.encounters) ||
    !instance.encounters.length ||
    instance.encounters.length > 16
  )
    return;
  const known = new Set(
    tables.JournalEncounter.filter(
      (row) => row.JournalInstanceID === local.ID,
    ).map((row) => row.ID),
  );
  const encounters = instance.encounters.filter((e) => known.has(e.id));
  if (new Set(encounters.map((e) => e.id)).size !== encounters.length) return;
  const bosses = await boundedMap(encounters, 2, signal, (b) =>
    get<Boss>("journal-encounter", b.id),
  );
  const pairs = bosses.flatMap((b) => journalPairs(instance, b, season));
  if (!pairs.length || pairs.length > 120) return;
  const entities = await lookupGearEntities(
    [...new Set(pairs.map((p) => p.itemId))],
    locale === "ru" ? "ru_RU" : "en_US",
    signal,
    { includeSources: false },
  );
  const loot: FarmLoot[] = pairs.flatMap(({ itemId, ...row }) => {
    const entity = entities.find((e) => e.externalId === itemId);
    return entity ? [{ ...row, entity }] : [];
  });
  if (
    !loot.length ||
    !loot[0].entity.buildId ||
    loot.some((l) => l.entity.buildId !== loot[0].entity.buildId)
  )
    return;
  return {
    instance: {
      name: instance.name,
      externalId: instance.id,
      id: undefined,
      iconUrl: undefined,
    },
    loot,
  };
}
