# Forever · 51 рейдовый предмет · 13 декабря 2026

[Подбор на DEV](https://dev.wowarcana.com/ru/wow/forever/auction) · обработчик `172323a1f` · сайт `f016ed1eb`. Прод не менялся.

В каталог добавлены 8 вещей из Barrow Deeps, 36 из Hyjal Summit и 7 с Ониксии. Всего 243 предмета с 19 из 22 встреч. Источники трёх оставшихся встреч по-прежнему неизвестны. Для второго предмета комплекта Scale of the Gods, Bark of the Scale, разрешён импорт уже имеющейся вещи. Босс для неё не назначен.

## Достоверность

- Сверены идентификаторы, названия, качество, уровень и доступные названия иконок с API Wowhead Forever. [Контрольные суммы](../scripts/forever-auction/raid-wowhead.json) для 52 карточек с учётом Bark of the Scale и 60 заклинаний. Связи с боссами взяты из [таблиц добычи](../scripts/forever-auction/raid-proof.json), включая WOWTBC, NeverFF и Raid Loot Finder.
- Отдельная сборка [WoWSims Forever b493565a](https://github.com/wowsims/forever/tree/b493565a7fd2627997bb742643b360eb11ef4d6d) используется для рейдов и профилей с этими предметами. Обычный поиск сохранил старый движок. [Измерения в рейдовых журналах](https://github.com/wowsims/forever/pull/1536) охватывают девять видов оружия. Размеры выборок различаются, например для Secare’alas данные получены от одного игрока.
- Бонусы Эскхандара за две и три вещи работают. [Для четырёх](https://www.wowhead.com/forever/item=18204) известны шанс 1% при атаке ближнего боя и время призыва 120 секунд. [Разработчики симулятора](https://github.com/wowsims/forever/pull/1503) не подтвердили параметры урона духа.
- [Matron’s Call](https://www.wowhead.com/forever/spell=1305732) может призвать дракончика на 15 секунд с перерывом не менее 45 секунд. [60.tools](https://www.60.tools/items/278551-matrons-call) и [QuestCore](https://questcorehq.com/wowdb/forever/item/278551/matrons-call) не дают достаточных измерений частоты призыва и урона. В обоих случаях статы предметов учитываются, урон призванного существа исключён. При изменении экипировки с такими призывами есть предупреждение.
- DPS относится к заданному профилю и бою. Потеря угрозы, обнаружение скрытности, снятие яда и другие утилитарные свойства не получают произвольной надбавки к урону. У целей симулятора нет запаса маны для похищения Soulrip Staff. Независимая проверка ForeverSims доступна только для совместимых замен.

## Проверки

360 тестов Python и 211 тестов Go прошли. Сборка сайта, TypeScript и проверки локализации прошли. Повторный прогон охватил 1 171 уникальный предмет и 1 314 связей между предметами и боссами без пропусков. WoWSims пропустил два теста вне проверяемой группы (Ravager и Spinal Reaper отсутствуют в его каталоге). Для каждого из 51 предмета выполнены по 750 боёв с полным эффектом, повторным контролем и отключением обработчика с сохранением базовых характеристик. У двух вещей без отдельного эффекта сохранена принадлежность к комплекту. Полный контроль совпал во всех случаях.

У 17 предметов изменился DPS в стандартном сценарии, ещё у трёх при входящих ударах или против зверя. Уникальные классовые условия дополнительно проверены тестами WoWSims, включая оба тотема шамана. Регистрация обработчика не означает срабатывание в каждом бою. Нулевое изменение не исключает эффект в другом сценарии.

### Комплекты

Сравнение одинаковой экипировки с включёнными и отключёнными бонусами, по 750 боёв на вариант. Значение для трёх вещей Эскхандара включает оба бонуса.

- Scale of the Gods × 2 · +28.64 DPS
- Spirit of Eskhandar × 2 · +5.87 DPS
- Spirit of Eskhandar × 3 · +11.66 DPS

### Поиск на DEV

Гостевые контрольные персонажи, полный перебор выбранного пустого слота, нулевой бюджет. Время включает очередь и опрос API. Измерения ниже сделаны при параллельной проверке движка. Прирост с пустого слота не относится к уже одетому персонажу.

| Профиль | Рейд | Результат | Прирост DPS | Секунд |
|---|---|---|---:|---:|
| mage-fire | hyjal-summit | Prism of Duality | +15.24 | 10.35 |
| rogue-combat | onyxias-lair | Deathbringer | +166.49 | 58.86 |
| hunter-marksmanship | hyjal-summit | Featherstorm Longbow | +950.75 | 6.96 |
| paladin-retribution | barrow-deeps | Strataspike | +397.69 | 21.96 |
| mage-fire | onyxias-lair | Shard of the Scale | +35.30 | 11.14 |

В последнем сценарии при уже надетом Bark of the Scale бонус за вторую вещь составил +28,64 DPS из суммарных +35,30. Chromium проверил этот результат, подсказку и иконку на DEV в RU/EN при ширине 390 и 1440. Все 52 карточки совпали по именам, 50 уникальных изображений проверены побайтово на входе DEV. Ещё два отдельных запроса на DEV с шаманом и воином подтвердили предупреждения о двух призывах.

После переключения сайта повторный подбор запястий прошёл для трёх рейдов, смешанного поиска с нулевым бюджетом и Некроситета. Смешанный запрос занял 49,61 с с очередью. Подбор в Некроситете остался на старом движке, 11,20 с. Время зависит от очереди и профиля. Проверены отказы при пустом, повторном и неизвестном источнике, а также изоляция гостевых запросов.

### Сверка 51 предмета

В колонке Δ приведено изменение среднего DPS от самого эффекта в парном сравнении. Для дополнительных условий показан отдельный результат. Все источники ведут на карточки Forever.

| Предмет | Босс | Профиль | Δ DPS | Особое условие |
|---|---|---|---:|---|
| [Shard of the Scale](https://www.wowhead.com/forever/item=17064) | Onyxia | mage-fire | +0.000 | — |
| [Ancient Cornerstone Grimoire](https://www.wowhead.com/forever/item=17067) | Onyxia | rogue-combat | +15.473 | — |
| [Deathbringer](https://www.wowhead.com/forever/item=17068) | Onyxia | warrior-fury | +5.155 | — |
| [Vis'kag the Bloodletter](https://www.wowhead.com/forever/item=17075) | Onyxia | warrior-fury | +10.862 | — |
| [Eskhandar's Left Claw](https://www.wowhead.com/forever/item=18202) | Bandalar | warrior-fury | +3.179 | — |
| [Eskhandar's Right Claw](https://www.wowhead.com/forever/item=18203) | Sylvestris Dusksong | warrior-fury | +6.398 | — |
| [Eskhandar's Pelt](https://www.wowhead.com/forever/item=18204) | Chillhowl | mage-fire | +0.000 | — |
| [Eskhandar's Collar](https://www.wowhead.com/forever/item=18205) | Onyxia | mage-fire | +0.000 | — |
| [Deceit](https://www.wowhead.com/forever/item=228162) | Onyxia | warrior-fury | +0.000 | — |
| [Dreampiercer](https://www.wowhead.com/forever/item=278202) | Bandalar | warrior-fury | +0.000 | — |
| [Seed of Eternity](https://www.wowhead.com/forever/item=278208) | Bandalar | mage-fire | +0.000 | — |
| [Grovewalker Treads](https://www.wowhead.com/forever/item=278211) | Bandalar | druid-balance | +0.000 | — |
| [Bulwark of Lost Seasons](https://www.wowhead.com/forever/item=278216) | Ancient of Decay | warrior-fury | +0.000 | Входящие удары +1.39 |
| [Wyr'raendor, the Rotcleaver](https://www.wowhead.com/forever/item=278217) | Ancient of Decay | warrior-fury | +9.902 | — |
| [Rumination](https://www.wowhead.com/forever/item=278218) | Time-Lost Battalion | warrior-fury | +10.872 | — |
| [Featherstorm Longbow](https://www.wowhead.com/forever/item=278219) | Sylvestris Dusksong | hunter-marksmanship | +11.989 | — |
| [Yjn'raathma, Sword of the Still Wind](https://www.wowhead.com/forever/item=278224) | Tracker Stillwind | warrior-fury | +6.083 | — |
| [Soulrip Staff](https://www.wowhead.com/forever/item=278229) | Kathris the Haunted | mage-fire | +3.702 | — |
| [Robe of Withered Boughs](https://www.wowhead.com/forever/item=278236) | Ancient of Decay | mage-fire | +0.000 | — |
| [Mask of Festering Madness](https://www.wowhead.com/forever/item=278237) | Ancient of Decay | druid-balance | +0.000 | — |
| [Thornrot Treads](https://www.wowhead.com/forever/item=278238) | Ancient of Decay | shaman-elemental | +0.033 | — |
| [Sporebloom Bracers](https://www.wowhead.com/forever/item=278250) | Ancient of Decay | druid-balance | +0.000 | — |
| [Greathelm of the Colossus](https://www.wowhead.com/forever/item=278258) | Time-Lost Battalion | paladin-retribution | +0.000 | — |
| [Phantom Commander Cloak](https://www.wowhead.com/forever/item=278259) | Time-Lost Battalion | mage-fire | +0.000 | — |
| [Vaelorian's Clutches](https://www.wowhead.com/forever/item=278264) | Time-Lost Battalion | rogue-combat | +1.874 | — |
| [Libram of the Wild Sky](https://www.wowhead.com/forever/item=278278) | Sylvestris Dusksong | paladin-retribution | +0.000 | Зверь +8.57 |
| [Skywarden Pendant](https://www.wowhead.com/forever/item=278298) | Sylvestris Dusksong | mage-fire | +0.000 | — |
| [Robe of Veiled Stars](https://www.wowhead.com/forever/item=278299) | Anara Chillwind | mage-fire | +0.000 | — |
| [Prism of Duality](https://www.wowhead.com/forever/item=278304) | Anara Chillwind | mage-fire | +7.713 | — |
| [Froststride Sabatons](https://www.wowhead.com/forever/item=278316) | Elder Minderel | paladin-retribution | +0.000 | — |
| [Old Gloomlurker Eye](https://www.wowhead.com/forever/item=278419) | Old Gloomlurker | mage-fire | +0.000 | — |
| [Leggings of Borrowed Flesh](https://www.wowhead.com/forever/item=278436) | Gharalis the Abyssal | hunter-marksmanship | +0.000 | — |
| [Totem of The Undergrove](https://www.wowhead.com/forever/item=278440) | Gharalis the Abyssal | shaman-elemental | +0.000 | — |
| [Rootbinder's Boots](https://www.wowhead.com/forever/item=278456) | Council of Thorns | druid-balance | +0.000 | — |
| [Secare'alas, Edge of Shattering Skies](https://www.wowhead.com/forever/item=278461) | Nythus the Dreambound | rogue-combat | +18.169 | — |
| [Foreststalker Treads](https://www.wowhead.com/forever/item=278480) | Elder Minderel | druid-balance | +0.000 | — |
| [Blackthorne Boots](https://www.wowhead.com/forever/item=278501) | Elder Minderel | mage-fire | +7.897 | — |
| [Boots of Hidden Tracks](https://www.wowhead.com/forever/item=278503) | Old Gloomlurker | druid-balance | +0.000 | — |
| [Gharalis' Nightmare](https://www.wowhead.com/forever/item=278504) | Gharalis the Abyssal | mage-fire | +0.000 | — |
| [Ring of Root and Star](https://www.wowhead.com/forever/item=278506) | Council of Thorns | mage-fire | +0.000 | Входящие удары +2.25 |
| [Matron's Call](https://www.wowhead.com/forever/item=278551) | Onyxia | warrior-fury | +0.000 | — |
| [Hexcalibur](https://www.wowhead.com/forever/item=278661) | Well of Sorrow | paladin-retribution | +12.005 | — |
| [Moonmist Mask](https://www.wowhead.com/forever/item=278929) | Well of Sorrow | druid-balance | +0.000 | — |
| [Mask of the Dreadmother](https://www.wowhead.com/forever/item=278936) | Khalith the Dreadspinner | druid-balance | +0.000 | — |
| [Venomclasp Gauntlets](https://www.wowhead.com/forever/item=278938) | Khalith the Dreadspinner | paladin-retribution | +0.000 | — |
| [The Hanging Thread](https://www.wowhead.com/forever/item=278939) | Khalith the Dreadspinner | mage-fire | +0.000 | — |
| [Totem of Elders](https://www.wowhead.com/forever/item=278963) | Elder Tangleclaw | shaman-elemental | +0.000 | Зверь +0.00 |
| [Nightsaber Leggings](https://www.wowhead.com/forever/item=279488) | Council of Thorns | druid-balance | +0.000 | — |
| [Chillhowl's Dominion](https://www.wowhead.com/forever/item=279493) | Chillhowl | paladin-retribution | +0.000 | — |
| [Abysswalker Greathammer](https://www.wowhead.com/forever/item=280206) | Gharalis the Abyssal | warrior-fury | +10.250 | — |
| [Darkened Apotheosis Signet](https://www.wowhead.com/forever/item=280213) | The Wild King | mage-fire | +0.000 | — |

## Повторная проверка

[Сырые результаты парных сравнений](raid-effects-samples.json). Сборка для рейдов использует собственные score, set-delta и db.json. Сопоставление хешей происходит при старте обработчика. Сборку следует поместить в raid-engine рядом с прежним reference-engine. Для работы нужны только score, set-delta, db.json, WOWSIMS-REVISION и LICENSE. Бинарные файлы stripped и registry предназначены для контрольных прогонов.

Команды из корня проекта с путями к исходникам WoWSims, новой папке сборки, папке результатов и прежней базе рынка. При повторном запросе к API изменение контрольной суммы требует сверки данных.

```sh
d=scripts/forever-auction
"$d/reference/build-raid.sh" "$checkout" "$bundle"
python3 "$d/review_raid_effects.py" "$out/wowhead" "$bundle/db.json"
python3 "$d/verify_raid_effects.py" "$bundle" "$base" "$out/samples.json" 750
python3 "$d/verify_raid_conditions.py" "$bundle" "$base" "$out/conditions.json"
python3 "$d/verify_drop_equipment.py" --bundle "$bundle" --database "$base" --report "$out/replay.json"
python3 "$d/verify_raid_dev.py" "$out"
node apps/web/scripts/verify-gear-raid-picker-dev.mjs "$out/ui" --set
```
