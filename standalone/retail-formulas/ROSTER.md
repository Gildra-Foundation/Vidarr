# Каркас специализаций Retail

Целевая метрика для всех ролей — исходящий урон. В столбце «Модель» указаны частичные реализации. SimC означает внешний отбор. Каждая пятёрка требует проверки SimC.

Две способности задают начальную область работы. Число записей талантов и рун со spell ID и строк списка приоритетов отражает наличие данных. Доступность способностей и исполнение ротации проверяются отдельно. Прочерк означает отсутствие импортированной ротации.

| ID | Специализация | Роль | Стат | Ресурсы | Способности | Таланты | Строки приоритетов | Модель | Механика |
|---:|---|---|---|---|---|---:|---:|---|---|
| 71 | WARRIOR ARMS | Урон | Strength | Rage | Mortal Strike (12294), Overpower (7384) | 135 | 148 | SimC | Расход ярости и усиление Mortal Strike |
| 72 | WARRIOR FURY | Урон | Strength | Rage | Bloodthirst (23881), Rampage (184367) | 135 | 121 | Slayer | Две руки, Enrage и замены атак в Recklessness |
| 73 | WARRIOR PROTECTION | Танк | Strength | Rage | Shield Slam (23922), Revenge (6572) | 138 | 71 | SimC | Сброс Shield Slam и расход ярости на Revenge |
| 65 | PALADIN HOLY | Лекарь | Intellect | Mana, HolyPower | Holy Shock (20473), Judgment (275773) | 165 | — | SimC | Враждебная цель Holy Shock и генерация энергии Света |
| 66 | PALADIN PROTECTION | Танк | Strength | HolyPower, Mana | Judgment (275779), Shield of the Righteous (53600) | 159 | 36 | SimC | Заряды Judgment и расход энергии Света |
| 70 | PALADIN RETRIBUTION | Урон | Strength | HolyPower, Mana | Blade of Justice (184575), Templar's Verdict (85256) | 150 | 41 | SimC | Генерация, переполнение и расход энергии Света |
| 253 | HUNTER BEAST MASTERY | Урон | Agility | Focus | Kill Command (34026), Barbed Shot (217200) | 143 | 55 | SimC | Атаки питомца и поддержание Frenzy |
| 254 | HUNTER MARKSMANSHIP | Урон | Agility | Focus | Aimed Shot (19434), Rapid Fire (257044) | 144 | 80 | Sentinel | Заряды Aimed Shot и тики Rapid Fire |
| 255 | HUNTER SURVIVAL | Урон | Agility | Focus | Wildfire Bomb (259495), Raptor Strike (186270) | 140 | 60 | SimC | Заряды бомбы и доступность цели в ближнем бою |
| 259 | ROGUE ASSASSINATION | Урон | Agility | Energy, ComboPoints | Mutilate (1329), Envenom (32645) | 144 | 49 | SimC | Яды, кровотечения и очки серии |
| 260 | ROGUE OUTLAW | Урон | Agility | Energy, ComboPoints | Sinister Strike (193315), Dispatch (2098) | 143 | 48 | SimC | Дополнительные удары и усиления Roll the Bones |
| 261 | ROGUE SUBTLETY | Урон | Agility | Energy, ComboPoints | Shadowstrike (185438), Eviscerate (196819) | 148 | 53 | SimC | Доступность скрытых атак и Shadow Dance |
| 256 | PRIEST DISCIPLINE | Лекарь | Intellect | Mana | Smite (585), Penance (47540) | 147 | — | SimC | Урон враждебной цели и тики Penance |
| 257 | PRIEST HOLY | Лекарь | Intellect | Mana | Smite (585), Holy Fire (14914) | 149 | — | SimC | Прямой и периодический урон Holy Fire |
| 258 | PRIEST SHADOW | Урон | Intellect | Mana, Insanity | Mind Blast (8092), Vampiric Touch (34914) | 153 | 64 | SimC | Генерация безумия и обновление периодического урона |
| 250 | DEATH KNIGHT BLOOD | Танк | Strength | Runes, RunicPower | Heart Strike (206930), Death Strike (49998) | 138 | 56 | SimC | Восстановление рун и расход силы рун |
| 251 | DEATH KNIGHT FROST | Урон | Strength | Runes, RunicPower | Obliterate (49020), Frost Strike (49143) | 134 | 85 | SimC | Killing Machine, Rime и тип оружия |
| 252 | DEATH KNIGHT UNHOLY | Урон | Strength | Runes, RunicPower | Festering Strike (85948), Scourge Strike (55090) | 135 | 64 | SimC | Призывы, болезни и расход рун |
| 262 | SHAMAN ELEMENTAL | Урон | Intellect | Mana, Maelstrom | Lightning Bolt (188196), Earth Shock (8042) | 153 | 80 | SimC | Перегрузка и накопление энергии Водоворота |
| 263 | SHAMAN ENHANCEMENT | Урон | Agility | Mana | Stormstrike (17364), Lava Lash (60103) | 143 | 113 | SimC | Удары обеими руками и стаки Maelstrom Weapon |
| 264 | SHAMAN RESTORATION | Лекарь | Intellect | Mana | Lightning Bolt (188196), Lava Burst (51505) | 150 | — | SimC | Критические попадания Lava Burst при Flame Shock |
| 62 | MAGE ARCANE | Урон | Intellect | Mana, ArcaneCharges | Arcane Blast (30451), Arcane Barrage (44425) | 141 | 50 | SimC | Влияние зарядов на ману, время каста и урон |
| 63 | MAGE FIRE | Урон | Intellect | Mana | Fireball (133), Pyroblast (11366) | 141 | 88 | SimC | Последовательность критов, Heating Up и Hot Streak |
| 64 | MAGE FROST | Урон | Intellect | Mana | Frostbolt (116), Flurry (44614) | 144 | 71 | SimC | Полёт снарядов и проверка заморозки при попадании |
| 265 | WARLOCK AFFLICTION | Урон | Intellect | Mana, SoulShards | Agony (980), Shadow Bolt (686) | 136 | 104 | SimC | Стаки Agony и генерация осколков |
| 266 | WARLOCK DEMONOLOGY | Урон | Intellect | Mana, SoulShards | Shadow Bolt (686), Hand of Gul'dan (1250273) | 138 | 61 | SimC | Расход осколков, число и время жизни бесов |
| 267 | WARLOCK DESTRUCTION | Урон | Intellect | Mana, SoulShards | Incinerate (29722), Chaos Bolt (116858) | 142 | 78 | SimC | Доли осколков и критический урон Chaos Bolt |
| 268 | MONK BREWMASTER | Танк | Agility | Energy | Keg Smash (121253), Blackout Kick (100784) | 165 | 62 | SimC | Пивные отвары и сокращение времени восстановления |
| 269 | MONK WINDWALKER | Урон | Agility | Energy, Chi | Tiger Palm (100780), Rising Sun Kick (107428) | 165 | 132 | SimC | Накопление ци и чередование способностей |
| 270 | MONK MISTWEAVER | Лекарь | Intellect | Mana | Tiger Palm (100780), Blackout Kick (100784) | 169 | — | SimC | Стаки Teachings of the Monastery и повторные удары |
| 102 | DRUID BALANCE | Урон | Intellect | Mana, AstralPower | Wrath (190984), Starsurge (78674) | 155 | 102 | SimC | Смена затмений и расход астральной мощи |
| 103 | DRUID FERAL | Урон | Agility | Energy, ComboPoints | Shred (5221), Rip (1079) | 155 | 71 | SimC | Зависимость кровотечения от очков серии |
| 104 | DRUID GUARDIAN | Танк | Agility | Rage | Mangle (33917), Maul (6807) | 158 | 56 | SimC | Медвежья форма и конкурирующие расходы ярости |
| 105 | DRUID RESTORATION | Лекарь | Intellect | Mana, Energy, ComboPoints | Moonfire (8921), Wrath (5176) | 160 | 42 | SimC | Смена формы, лунный огонь и окна атак кошки |
| 577 | DEMON HUNTER HAVOC | Урон | Agility | Fury | Blade Dance (188499), Chaos Strike (162794) | 138 | 36 | SimC | Возврат ресурса и замены атак при превращении |
| 581 | DEMON HUNTER VENGEANCE | Танк | Agility | Fury | Fracture (263642), Soul Cleave (228477) | 136 | 203 | SimC | Создание и поглощение фрагментов души |
| 1480 | DEMON HUNTER DEVOURER | Урон | Intellect | Fury | Consume (473662), Void Ray (473728) | 134 | 153 | SimC | Поглощение душ, канал Void Ray и превращение |
| 1467 | EVOKER DEVASTATION | Урон | Intellect | Mana, Essence | Living Flame (361469), Disintegrate (356995) | 139 | 86 | SimC | Тики Disintegrate и бесплатный расход сущности |
| 1468 | EVOKER PRESERVATION | Лекарь | Intellect | Mana, Essence | Living Flame (361469), Fire Breath (357208) | 143 | — | SimC | Враждебная цель Living Flame и ступени Fire Breath |
| 1473 | EVOKER AUGMENTATION | Урон | Intellect | Mana, Essence | Ebon Might (395152), Eruption (395160) | 148 | 62 | SimC | Продление Ebon Might и разделение личного урона и усилений группы |
