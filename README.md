# Vidarr · Gear Picker

Подбор экипировки для WoW Retail и Forever. Основа — [Gildra master за 21 декабря 2026 года](https://github.com/Gildra-Foundation/Gildra/tree/f65e491d19790a21199a5501722d1d8be1df0347). [Сверка веток и истории](reports/history/README.md) · [Ротации и измерения](docs/gildra-engine/2026-12-21-rotations.md) · [Архив исходников](https://github.com/Gildra-Foundation/Vidarr/tree/history/gear-picker).

## С чего начать

| Задача | Код |
| --- | --- |
| Изменить ротации и сравнение | [Редактор](apps/web/components/wow/shared/combat) · [Профили](apps/web/lib/wow/gear/combatStore.ts) · [Повтор расчёта](apps/web/lib/wow/gear/rotationReplay.ts) |
| Изменить правила перебора, стоимость и ранжирование | [Ядро Rust](packages/gear-core/README.md) · [Forever](packages/gear-core/forever.rs) · [Retail](packages/gear-core/retail.rs) |
| Проверить, как выбирается лучший комплект | [DPS и погрешность Forever](packages/gear-core/fights.rs) · [Рекомендации Retail](packages/gear-core/results.rs) |
| Изменить очередь, калибровку или поиск Forever | [market_jobs.py](scripts/forever-auction/market_jobs.py) · [market_search.py](scripts/forever-auction/market_search.py) · [gear_core.py](scripts/forever-auction/gear_core.py) |
| Изменить поиск и источники Retail | [Планировщик](apps/web/lib/wow/auctionGearPlanner.ts) · [Обход рынка](apps/web/lib/wow/auctionGearRunner.ts) · [Добыча и рейды](apps/web/lib/wow/gearFarm) |
| Изменить связку с симулятором | [WoWSims](scripts/forever-auction/reference) · [ForeverSims](scripts/forever-auction/score.rs) · [SimulationCraft](backend/internal/rotationlab) · [Патчи](infra/simc) |
| Изменить форму подбора | [ForeverPicker](apps/web/components/wow/forever/ForeverPicker.tsx) · [AuctionGearOptimizer](apps/web/components/wow/audit/AuctionGearOptimizer.tsx) · [GearFarmPlanner](apps/web/components/wow/audit/GearFarmPlanner.tsx) |
| Изменить API или импорт | [Маршруты](apps/web/app/api/wow) · [Общие модули](apps/web/lib/wow/gear) · [Аддон инвентаря](addons/WowArcanaForever) |

## Локальная проверка

Для Linux нужны Node.js 22 с поддержкой TypeScript, npm, Python 3.11+, Rust и Cargo. Для Go-тестов нужна версия из [go.mod](backend/go.mod) или новее. Из корня репозитория выполните

```sh
rustup target add wasm32-unknown-unknown
npm ci
npm test
python3 -B -m unittest discover -s scripts/auction-combat -q
(cd backend && go test ./...)
```

Команда `npm test` собирает обе версии ядра во временную папку, запускает Rust, Python, тесты WebAssembly и регрессии аукциона. Для работы с постоянной сборкой и проверки всех 17 наборов планировщика выполните

```sh
sh packages/gear-core/build.sh "$PWD/.artifacts/gear"
export GILDRA_GEAR_LIBRARY="$PWD/.artifacts/gear/libgear.so"
export GILDRA_GEAR_WASM="$PWD/.artifacts/gear/gear.wasm"
npm run test:gear-planner -w @gildra/web
npm run test:rotations
```

Расширенная проверка восстановления заданий и очередей запускается через `sh packages/gear-core/check.sh --reliability`. Отдельная проверка [названий источников](apps/web/scripts/test-farm-frequency.mjs#L63) в исходной ревизии ожидает английское имя Lyn the Ignored для русского интерфейса. В словаре уже есть перевод «Лин Забытый». Расхождение воспроизводится в обоих репозиториях.

## Бенчмарки и отчёты

- [Первоначальная сверка с dev](reports/source-audit.md) · [План движка](docs/gildra-engine) · [Замеры страницы подбора](docs/performance) · [Выпуски](docs/gear-releases.md)

- [Сводка переноса на Rust](docs/reports/rust-gear/2026-12-20.md), [проверки боевых расчётов](docs/reports/auction-combat), [история замеров](docs/reports), [качество и скорость Forever](docs/forever).
- [Бенчмарки ядра](packages/gear-core/benchmarks), [прогоны Forever](scripts/forever-auction/benchmarks), [производительность Retail](apps/web/tests/auction/performance), [эксперименты по симуляции](scripts/auction-combat).
- [Архив результатов вне исходного репозитория](reports/README.md) с таблицами, замерами и протоколами проверок.

## Границы репозитория

Ядро и офлайн-тесты собираются отдельно. Компоненты React и маршруты Next.js предназначены для подключения к Gildra. Им нужны авторизация, хранилище персонажей, общие компоненты Atlas и оформление сайта. Внешние симуляторы, снимки игровых баз, активные сессии, приватные запросы и рабочие ключи сюда не входят. Для живых прогонов нужны соответствующие сервисы и каталоги. [Проба каталога](integrations/gildra/auction-live-probe/main.go) рассчитана на сборку в исходном Go-модуле Gildra.

Вспомогательные модули каталога, переменных окружения, источников добычи и графики сокращены до потребностей подбора. Пути сохранены для сопоставления с исходной версией. Условия использования приведены в [LICENSE](LICENSE) и [NOTICE](NOTICE).
