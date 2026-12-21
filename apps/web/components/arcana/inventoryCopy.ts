export const inventoryCopy = {
  ru:{
    alliance:"Альянс",horde:"Орда",
    view:"Вид персонажа", failed:"Не удалось сохранить 2D-портрет.",
    ranged:"Дальний бой",
    partial:"Часть обликов недоступна",
    body:"Модель для примерки", female:"Жен.", male:"Муж.",
    hint:"Внешность условная. Экипировка из WoWSims.",
    races:["Дворф","Гном","Человек","Ночной эльф","Орк","Таурен","Тролль","Нежить"]
  },
  en:{
    alliance:"Alliance",horde:"Horde",
    view:"Character view", failed:"Could not capture a 2D portrait.",
    ranged:"Ranged weapon",
    partial:"Some appearances unavailable",
    body:"Preview model", female:"Female", male:"Male",
    hint:"Preview appearance with gear from WoWSims.",
    races:["Dwarf","Gnome","Human","Night elf","Orc","Tauren","Troll","Undead"]
  }
} as const;
