# Сверка Gear Picker с Gildra

Источник — Gildra dev, коммит `6e524e5a0ba2daeeb239a4442e778c38b4ac0d64`. Сверены идентификаторы содержимого Git для каждого файла по указанным префиксам. Таблица описывает этот перенос и не обновляется автоматически.

| Каталог или префикс | В Gildra | В Vidarr | Совпадают побайтно |
| --- | ---: | ---: | ---: |
| `packages/gear-core/` | 44 | 44 | 44 |
| `scripts/forever-auction/` | 614 | 614 | 614 |
| `scripts/auction-combat/` | 133 | 133 | 133 |
| `apps/web/lib/wow/gear` | 83 | 83 | 82 |
| `apps/web/lib/wow/auctionGear` | 42 | 42 | 42 |
| `apps/web/tests/auction/` | 206 | 206 | 206 |
| `apps/web/tests/farm-upgrades/` | 14 | 14 | 14 |
| `backend/internal/rotationlab/` | 51 | 51 | 51 |
| `docs/reports/rust-gear/` | 5 | 5 | 5 |
| `docs/reports/auction-combat/` | 15 | 15 | 15 |
| `docs/gildra-engine/` | 6 | 6 | 6 |
| `infra/simc/` | 14 | 14 | 14 |
| `addons/WowArcanaForever/` | 4 | 4 | 4 |

В `gearFarm/runner.ts` ссылка на портрет Nymrissa берётся напрямую по тому же пути, чтобы не переносить библиотеку гайдов по боссам.

Вне таблицы находятся общие зависимости, маршруты и компоненты интерфейса. Из исходных таблиц производительности отобраны строки страницы `/wow/forever/auction` для двух языков. Из теста панели персонажа выделен сценарий Gear Picker. Из журнала выпусков отобраны записи о подборе. История веток Gildra, отдельный клиент Windows, приватные данные и вся оболочка сайта в этот перенос не входят.
