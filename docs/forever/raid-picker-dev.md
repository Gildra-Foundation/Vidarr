# Forever · рейды на DEV · 13 декабря 2026

[Подбор](https://dev.wowarcana.com/ru/wow/forever/auction) · обработчик `1672b9e2e` · сайт `43595dd17`. Прод не менялся.

Проверены все 22 встречи. В поиск включены 192 предмета с 19 встреч, в том числе в смешанном режиме с аукционом. Шансы добычи не оценивались.

## Сверка источников

Сопоставлены таблицы WOWTBC для [Barrow Deeps](https://wowtbc.gg/warcraftforever/loot-tables/raids/barrow-deeps/), [Hyjal Summit](https://wowtbc.gg/warcraftforever/loot-tables/raids/hyjal-summit/) и [Ониксии](https://wowtbc.gg/warcraftforever/loot-tables/raids/onyxia-s-lair/), [Raid Loot Finder](https://wowforeverraid.com/raid-loot), NeverFF и [WoWSims Forever](https://github.com/wowsims/forever/blob/b493565a7fd2627997bb742643b360eb11ef4d6d/assets/database/db.json). [Источники по предметам и контрольные суммы](../scripts/forever-auction/raid-proof.json). Индексы refs указывают на urls конкретного босса, начиная с нуля.

Допуск требует запись в WoWSims и совпадение ID, названия и уровня предмета с WOWTBC либо подтверждение ID из двух других источников. Привязка Time-Lost Battalion идёт через встречу 3339, без подстановки вымышленного NPC. Из 268 записей исключены 51 с эффектами или комплектами, 23 без записи экипировки в WoWSims и 2 без достаточного подтверждения источника. Ноль у трёх боссов тюремного крыла означает отсутствие подтверждённых записей. Полный критерий 22/22 остаётся открытым.

| Рейд | Встреча | Найдено | В подборе |
|---|---|---:|---:|
| barrow-deeps | Chillhowl | 11 | 8 |
| barrow-deeps | Elder Tangleclaw | 11 | 9 |
| barrow-deeps | Khalith the Dreadspinner | 11 | 7 |
| barrow-deeps | Well of Sorrow | 11 | 8 |
| barrow-deeps | Amethrax | 11 | 10 |
| barrow-deeps | Del’lynar Songwood | 0 | 0 |
| barrow-deeps | Ravus and Darlissa | 0 | 0 |
| barrow-deeps | Sonya Darkhallow | 0 | 0 |
| hyjal-summit | Bandalar | 19 | 15 |
| hyjal-summit | Ancient of Decay | 20 | 13 |
| hyjal-summit | Time-Lost Battalion | 19 | 15 |
| hyjal-summit | Sylvestris Dusksong | 18 | 14 |
| hyjal-summit | Old Gloomlurker | 18 | 16 |
| hyjal-summit | Gharalis the Abyssal | 19 | 15 |
| hyjal-summit | Kathris the Haunted | 11 | 7 |
| hyjal-summit | Anara Chillwind | 17 | 15 |
| hyjal-summit | Elder Minderel | 15 | 11 |
| hyjal-summit | Tracker Stillwind | 12 | 7 |
| hyjal-summit | Council of Thorns | 6 | 3 |
| hyjal-summit | Nythus the Dreambound | 8 | 7 |
| hyjal-summit | The Wild King | 6 | 2 |
| onyxias-lair | Onyxia | 25 | 10 |

## Прогоны

357 тестов Python прошли. Сборка web и TypeScript прошли. Повторный запуск в WoWSims для 1 120 уникальных предметов покрыл 1 263 маршрута без пропусков. Короткие прогоны проверяли совместимость и повторяемость. Для 10 контрольных профилей по 25 исходных боёв совпали с предыдущей сборкой.

Гостевой огненный маг, пустые запястья, полный перебор одного слота, 750 боёв на вариант. Прирост относительно пустого слота, контрольный профиль без пользовательских данных. Смешанный режим использует все три рейда и нулевой бюджет. Время включает очередь и опрос API.

| Поиск | Предмет | Прирост DPS | Боёв | Секунд |
|---|---|---:|---:|---:|
| barrow-deeps | Manaflow Bracers | +8.60 | 1500 | 13.92 |
| hyjal-summit | Moonwake Bands | +22.65 | 3000 | 21.86 |
| onyxias-lair | Black Court Bindings | +22.01 | 1500 | 13.41 |
| combined | Moonwake Bands | +22.65 | 4500 | 28.44 |
| scholomance | Necropile Cuffs | +12.67 | 1500 | 11.27 |

Во всех пяти запросах проверены бюджет, привязка всех источников, выбранный слот, статистическая значимость результата и изоляция от второй гостевой сессии. Пустой список, неизвестная локация и повтор рейда получили HTTP 400. Проверены все 187 уникальных файлов иконок на локальном HTTP-входе DEV и записи для 192 предметов. В Chromium на публичном DEV проверены выбор трёх рейдов, результат Ониксии, изображение, всплывающая подсказка и отсутствие горизонтального переполнения при ширине 390 и 1440 на русском и английском языках. Имена рейдов и новых предметов остаются на английском.

## Повторная проверка

Из корня репозитория с заданными путями к исходной базе и собранному комплекту WoWSims с рейдовым дополнением. Для сверки исторических данных используется сохранённый каталог исходных страниц. В пустую папку загрузятся актуальные версии, и изменение снимка потребует повторной проверки.

```sh
python3 scripts/forever-auction/review_raid_loot.py "$snapshots"
python3 scripts/forever-auction/loot_catalog.py --database "$db"
python3 scripts/forever-auction/picker_media.py "$db"
python3 -m unittest discover -s scripts/forever-auction -q
python3 scripts/forever-auction/verify_drop_equipment.py --bundle "$bundle" --database "$db" --report "$out/replay.json"
python3 scripts/forever-auction/verify_raid_dev.py "$out"
node apps/web/scripts/verify-gear-raid-picker-dev.mjs "$out/browser"
```
