// Pinned WoWSims Forever control builds. Expose only tested talent layouts.
export const foreverControls:Record<string,{actor:string; talents:string; actions:Record<string,[number,string,string,string,string,string]>}> = {
  "druid-balance":{actor:"balanceDruid",talents:"5532220115001321--5553",actions:{
    "moonfire":[9835, "Moonfire", "Лунный огонь", "Instant damage and a periodic effect.", "Мгновенный и периодический урон.", "/images/wow/forever/abilities/spell_nature_starfall.jpg"],
    "starfire":[9876, "Starfire", "Звёздный огонь", "A long Arcane cast.", "Долгое заклинание тайной магии.", "/assets/wow/ui/forever/rotation/starfire.webp"],
    "wrath":[9912, "Wrath", "Гнев", "A quick Nature cast.", "Быстрая атака силами природы.", "/images/wow/forever/abilities/spell_nature_abolishmagic.jpg"],
  }},
  "hunter-marksmanship":{actor:"hunter",talents:"5-0053452511522051-5",actions:{
    "serpent-sting":[13555, "Serpent Sting", "Укус змеи", "Poison the target over time.", "Отравляет цель на время.", "/assets/wow/ui/forever/rotation/serpent-sting.webp"],
    "aimed-shot":[20904, "Aimed Shot", "Прицельный выстрел", "A powerful ranged cast.", "Мощная атака с подготовкой.", "/assets/wow/ui/forever/rotation/aimed-shot.webp"],
    "multi-shot":[2643, "Multi-Shot", "Залп", "Shoot multiple nearby enemies.", "Поражает несколько противников.", "/images/wow/forever/abilities/ability_upgrademoonglaive.jpg"],
    "arcane-shot":[14287, "Arcane Shot", "Чародейский выстрел", "An instant Arcane shot.", "Мгновенный выстрел тайной магией.", "/assets/wow/ui/forever/rotation/arcane-shot.webp"],
  }},
  "mage-fire":{actor:"mage",talents:"0502052001001-55500001230133031-003",actions:{
    "fire-blast":[10199, "Fire Blast", "Огненный взрыв", "Instant Fire damage.", "Мгновенный урон от огня.", "/images/wow/forever/abilities/spell_fire_fireball.jpg"],
    "fireball":[10151, "Fireball", "Огненный шар", "A Fire cast with lingering damage.", "Атака огнём с периодическим уроном.", "/images/wow/forever/abilities/spell_fire_flamebolt.jpg"],
    "scorch":[10207, "Scorch", "Ожог", "A short Fire cast.", "Быстрое заклинание огня.", "/assets/wow/ui/forever/rotation/scorch.webp"],
  }},
  "paladin-retribution":{actor:"retributionPaladin",talents:"050050002-503-05233011201301351",actions:{
    "judgement":[20271, "Judgement", "Правосудие", "Release the active seal.", "Высвобождает активную печать.", "/assets/wow/ui/forever/rotation/judgement.webp"],
    "seal-of-command":[20920, "Seal of Command", "Печать повиновения", "Empower melee swings with Holy damage.", "Даёт атакам шанс нанести урон светом.", "/assets/wow/ui/forever/rotation/seal-of-command.webp"],
    "hammer-of-wrath":[24239, "Hammer of Wrath", "Молот гнева", "Finish low-health enemies.", "Добивает раненую цель.", "/assets/wow/ui/forever/rotation/hammer-of-wrath.webp"],
    "holy-strike":[10333, "Holy Strike", "Святой удар", "A melee attack with Holy damage.", "Удар в ближнем бою с уроном светом.", "/assets/wow/ui/forever/rotation/holy-strike.webp"],
  }},
  "priest-shadow":{actor:"dpsPriest",talents:"00530200103-3-50042201251312051",actions:{
    "shadow-word-pain":[10894, "Shadow Word: Pain", "Слово Тьмы: Боль", "Apply periodic Shadow damage.", "Наносит периодический урон тьмой.", "/images/wow/forever/abilities/spell_shadow_shadowwordpain.jpg"],
    "mind-blast":[10947, "Mind Blast", "Взрыв разума", "A burst of Shadow damage.", "Наносит урон тьмой.", "/images/wow/forever/abilities/spell_shadow_unholyfrenzy.jpg"],
    "mind-flay":[18807, "Mind Flay", "Пытка разума", "Channel Shadow damage.", "Поддерживаемое заклинание тьмы.", "/images/wow/forever/abilities/spell_shadow_siphonmana.jpg"],
  }},
  "rogue-combat":{actor:"rogue",talents:"00530320201-3200132202012321551",actions:{
    "eviscerate":[11300, "Eviscerate", "Потрошение", "Finish a combo for damage.", "Завершает серию ударов, нанося урон.", "/assets/wow/ui/forever/rotation/eviscerate.webp"],
    "sinister-strike":[11294, "Sinister Strike", "Коварный удар", "Build a combo point.", "Добавляет приём в серию ударов.", "/images/wow/forever/abilities/spell_shadow_ritualofsacrifice.jpg"],
  }},
  "shaman-elemental":{actor:"elementalShaman",talents:"5500331023001351-05500001-053",actions:{
    "chain-lightning":[10605, "Chain Lightning", "Цепная молния", "Lightning jumps to nearby targets.", "Молния переходит на соседние цели.", "/images/wow/forever/abilities/spell_nature_chainlightning.jpg"],
    "earth-shock":[10414, "Earth Shock", "Земной шок", "Instant Nature damage.", "Мгновенный урон от сил природы.", "/assets/wow/ui/forever/rotation/earth-shock.webp"],
    "lightning-bolt":[15208, "Lightning Bolt", "Молния", "Cast a bolt of lightning.", "Бьёт цель молнией.", "/images/wow/forever/abilities/spell_nature_lightning.jpg"],
  }},
  "warlock-destruction":{actor:"warlock",talents:"2550002013--0050355103101351",actions:{
    "immolate":[11668, "Immolate", "Жертвенный огонь", "Burn the target over time.", "Поджигает цель, нанося периодический урон.", "/images/wow/forever/abilities/spell_fire_immolation.jpg"],
    "death-coil":[17926, "Death Coil", "Лик смерти", "Drain health instantly.", "Мгновенно похищает здоровье.", "/images/wow/forever/abilities/spell_shadow_deathcoil.jpg"],
    "searing-pain":[17923, "Searing Pain", "Жгучая боль", "A short, high-threat Fire cast.", "Быстрая атака огнём с высокой угрозой.", "/assets/wow/ui/forever/rotation/searing-pain.webp"],
  }},
};
