type Drop = { boss: string; dropper?: { en: string } };

export function lootSource(row: Drop) {
  return row.dropper?.en ?? row.boss;
}

// Keep plain NPC links working when an encounter and its lead share a name.
export function encounterSource(rows: Drop[]) {
  if (!rows.length) return "";
  const first = lootSource(rows[0]);
  return rows.some(row => lootSource(row) !== first) ? "encounter:" + rows[0].boss : first;
}

export function groupedSources(rows: Drop[]) {
  const sources = new Map<string, string>();
  const first = new Map<string, string>();
  for (const row of rows) {
    if (!row.boss) continue;
    if (!first.has(row.boss)) first.set(row.boss, lootSource(row));
    else if (first.get(row.boss) !== lootSource(row)) sources.set("encounter:" + row.boss, row.boss);
  }
  return sources;
}

// Explicit boss jumps replace item filters but preserve the player's class and spec.
export function bossLootQuery(lootFrom: string) {
  return { lootFrom, raidItem: "", lootSearch: "", lootLevel: "", lootSlot: "", showDrops: "" };
}

export function disputedDrop(slug: string, boss: string, id: number) {
  if (slug !== "hyjal-summit" || id !== 278441 || boss !== "Gharalis the Abyssal") return;
  return {
    alternate: "Nythus the Dreambound",
    en: "Unconfirmed. Method and WoW Forever Progress list Gharalis. WoWTBC lists Nythus.",
    ru: "Источник не подтверждён. Method и WoW Forever Progress указывают Гаралиса, WoWTBC — Нитуса.",
  };
}

export function matchesDropBoss(row: Drop & { disputed?: { alternate: string } }, boss: string) {
  return lootSource(row) === boss || row.disputed?.alternate === boss;
}

// Older shared URLs used NPCs from outside these instances.
export function currentLootSource(slug: string, selected: string) {
  if (slug === "ruins-of-lordaeron" && selected === "Verog the Dervish") return "Fallen Necromancer";
  if (slug === "hall-of-thanes" && selected === "Tunnel Rat Digger") return "Enraged Apparition";
  return selected;
}
