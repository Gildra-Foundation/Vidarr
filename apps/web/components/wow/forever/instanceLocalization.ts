import terms from "./dungeonTermsRu.json";
import type { Lang } from "@/lib/i18n-paths";
/** English remains the canonical key for both client names and community translations. */
// Map/client names: apps/web/data/wow/map/maps.json (IDs listed in UX research).
// Alterac: map/eras.json; Sunken Temple: Blizzard ru-ru/news/23739169.
const names: Record<string, string> = {
  "Winterspring": "Зимние Ключи",
  "The Barrow Deeps": "Глубины узилища", "Hyjal Summit": "Вершина Хиджала", "Onyxia’s Lair": "Логово Ониксии",
  "Mount Hyjal": "Гора Хиджал", "Nordrassil": "Нордрассил",
  "Wailing Caverns": "Пещеры Стенаний",
  "Uldaman": "Ульдаман",
  "Tirisfal Glades": "Тирисфальские леса",
  "Dun Morogh": "Дун Морог",
  "The Deadmines": "Мертвые копи",
  "Wetlands": "Болотина",
  "Maraudon": "Мародон",
  "Dustwallow Marsh": "Пылевые топи",
  "Azshara": "Азшара",
  "Un’Goro Crater": "Кратер Ун'Горо",
  "Ironforge": "Стальгорн",
  "Ragefire Chasm": "Огненная Пропасть",
  "Zul’Farrak": "Зул'Фаррак",
  "Blackfathom Deeps": "Непроглядная Пучина",
  "Stranglethorn Vale": "Тернистая долина",
  "The Stockade": "Тюрьма",
  "Gnomeregan": "Гномреган",
  "Dire Maul": "Забытый город",
  "Blackrock Depths": "Глубины Черной горы",
  "Blackrock Spire": "Пик Черной горы",
  "Razorfen Downs": "Курганы Иглошкурых",
  "Razorfen Kraul": "Лабиринты Иглошкурых",
  "Scarlet Monastery": "Монастырь Алого ордена",
  "Shadowfang Keep": "Крепость Темного Клыка",
  "Stratholme": "Стратхольм",
  "Scholomance": "Некроситет",
  "Sunken Temple": "Затонувший храм",
  "Alterac Mountains": "Альтеракские горы",
  // Forever NPC pages at warcraft-forever.ru/npc/{id}/, checked 2026-12-08.
  // Zone labels at warcraft-forever.ru/npc/250483/ and /npc/261319/.
  "Ruins of Lordaeron": "Руины Лордерона",
  // Forever community names: wow-forever.ru/dungeons/ and warcraftforever.games/ru/guides/dungeons-and-raids.
  "Hall of Thanes": "Чертоги танов",
  "Excavation Site": "Раскопки Вельгара",
  "City of Dalaran": "Город Даларан",
  "The Drowned City": "Затонувший город",
  "Krol’dok Stronghold": "Крепость Крол'док",
  "Alcaz Prison": "Тюрьма Алькац",
  "Blackmaw Hold": "Крепость Черночревов",
  "Shaper’s Terrace": "Терраса Создателя",
  "Riverglades": "Ривергледс",
  "The Hall of Thanes": "Чертоги танов",
  "Lord Valthalak": "Лорд Вальтхалак", // 16042
  "Tsu’zee": "Цу'зи", // 11467
  "Lord Hel’nurath": "Лорд Хел'нурат", // 14506
  "Ironspine": "Железноспин", // 6489
  "Fallen Champion": "Павший воитель", // 6488
  "Azshir the Sleepless": "Азшир Неспящий", // 6490
  "Hearthsinger Forresten": "Певчий Форрестен", // 10558
  "Skul": "Череп", // 10393
  "Stonespine": "Каменный Гребень", // 10809
  "Miner Johnson": "Шахтер Джонсон", // 3586
};
export function instanceName(name: string, lang: Lang): string {
  // Keep the legacy guide and loot key stable. NPC 6243 is Gelihast in the client.
  if (lang !== "ru") return name === "Geilhast" ? "Gelihast" : name;
  const count = name.match(/^\d+ × /)?.[0] ?? "";
  return count + name.slice(count.length).split(" · ").map(part => {
    const key = part.replace(/['‘]/g, "’");
    return names[key] ?? terms[key as keyof typeof terms] ?? part;
  }).join(" · ");
}
