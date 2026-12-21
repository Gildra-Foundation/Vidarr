export const ABILITY_ICONS: Record<string, string> = {
  "bloodthirst": "/assets/abilities/bloodthirst.jpg",
  "bloodbath": "/assets/abilities/bloodthirst.jpg",
  "raging-blow": "/assets/abilities/raging-blow.jpg",
  "crushing-blow": "/assets/abilities/raging-blow.jpg",
  "rampage": "/assets/abilities/rampage.jpg",
  "execute": "/assets/abilities/execute.jpg",
  "odyns-fury": "/assets/abilities/odyns-fury.jpg",
  "whirlwind": "/assets/abilities/whirlwind.jpg",
  "recklessness": "/assets/abilities/recklessness.jpg",
  "heroic-leap": "/assets/abilities/heroic-leap.jpg",
  "avatar": "/assets/abilities/avatar.jpg",
  "bladestorm": "/assets/abilities/bladestorm.jpg",
  "bloodlust": "/assets/abilities/bloodlust.jpg",
};
/** Official JournalInstance.ButtonSmallFileDataID images from client 12.1.5.
 * Source identities, archive ranges and lossless conversion hashes accompany
 * the local files in /assets/wow/instances/provenance.json. */
export const JOURNAL_INSTANCE_ICONS: Record<string, string> = {
  "windrunner-spire": "/assets/wow/instances/windrunner-spire.webp",
  "magisters-terrace": "/assets/wow/instances/magisters-terrace.webp",
  "murder-row": "/assets/wow/instances/murder-row.webp",
  "the-blinding-vale": "/assets/wow/instances/the-blinding-vale.webp",
  "maisara-caverns": "/assets/wow/instances/maisara-caverns.webp",
  "den-of-nalorakk": "/assets/wow/instances/den-of-nalorakk.webp",
  "voidscar-arena": "/assets/wow/instances/voidscar-arena.webp",
  "nexus-point-xenas": "/assets/wow/instances/nexus-point-xenas.webp",
  "venomous-abyss": "/assets/wow/instances/venomous-abyss.webp",
};

export function journalInstanceIcon(slug: string): string | null {
  return Object.hasOwn(JOURNAL_INSTANCE_ICONS, slug) ? JOURNAL_INSTANCE_ICONS[slug] : null;
}

export function abilityIcon(slug: string): string | null {
  return ABILITY_ICONS[slug] ?? null;
}
export function foreverRacePortrait(modelId: number) {
  return `/assets/wow/ui/forever/characters/${modelId}.webp`;
}

export const foreverFuryIcons: Readonly<Record<string,string>> = {
  bloodrage: "/assets/wow/ui/forever/rotation/bloodrage.webp",
  "heroic-strike": "/assets/wow/ui/forever/rotation/heroic-strike.webp",
  execute: "/assets/wow/ui/forever/rotation/execute.webp",
  "death-wish": "/images/wow/forever/abilities/spell_shadow_deathpact.jpg",
  bloodthirst: "/images/wow/forever/abilities/spell_nature_bloodlust.jpg",
  whirlwind: "/images/wow/forever/abilities/ability_whirlwind.jpg",
  cleave: "/images/wow/forever/abilities/ability_warrior_cleave.jpg",
  "sunder-armor": "/images/wow/forever/abilities/ability_warrior_sunder.jpg",
};
