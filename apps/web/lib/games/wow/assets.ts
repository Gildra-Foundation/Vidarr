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
