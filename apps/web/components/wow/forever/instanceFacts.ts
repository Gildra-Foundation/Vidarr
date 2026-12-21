import { newDungeons, returningDungeonDetails, type ForeverDungeon } from "./instanceData";
/** Every Forever dungeon by level band, as the catalogue lists them. */
export const allDungeons: readonly ForeverDungeon[] = [...newDungeons, ...returningDungeonDetails].sort((a, b) => a.min - b.min || a.max - b.max || a.name.localeCompare(b.name));
