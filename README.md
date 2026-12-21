# Vidarr · Gear Picker

Подбор экипировки для WoW Retail и Forever. Основа — [Gildra master за 21 декабря 2026 года](https://github.com/Gildra-Foundation/Gildra/tree/f65e491d19790a21199a5501722d1d8be1df0347). [Сверка веток и истории](reports/history/README.md) · [Ротации и измерения](docs/gildra-engine/2026-12-21-rotations.md) · [Архив исходников](https://github.com/Gildra-Foundation/Vidarr/tree/history/gear-picker).

## Лицензия

Проект в целом и новые авторские изменения распространяются по [GNU AGPLv3](LICENSE) (только версия 3). Если вы изменили программу и пользователи взаимодействуют с ней по сети, предложите им заметную бесплатную ссылку на полный соответствующий исходный код вашей версии (§ 13). При распространении копий соблюдайте §§ 4–6.

Прежние права MIT сохраняются для ранее опубликованного под MIT кода. Условия для сторонних компонентов и игровых материалов указаны в [NOTICE](NOTICE).

## Автономный запуск

Vidarr запускает [родные формы Retail](apps/web/components/wow/audit/CharacterUpgrades.tsx) и [Forever](apps/web/components/wow/forever/ForeverPicker.tsx) на [localhost](http://127.0.0.1:4173). Сборка не требует Next.js-сервера, учётной записи Gildra, базы сайта или деплоя. Клиент и маршруты собираются из исходников этого репозитория.

Для полной сборки используйте Linux x86_64, Node.js 22.18+, npm, Python 3.11+, Go 1.27 с автоматическим выбором toolchain, Rust с Cargo, Git, Make, g++ и системные заголовочные файлы. Нужен интернет для загрузки зависимостей. Из корня репозитория один раз выполните

```sh
npm ci
npm run setup
```

[Сборка](local/setup.sh) скачивает закреплённые версии SimulationCraft, WoWSims Forever и ForeverSims. Первый запуск компилирует C++, Go и Rust и может занять много времени. Для одной версии игры есть `npm run setup -- retail` и `npm run setup -- forever`. Переменная JOBS задаёт число параллельных задач Make. Если бинарники SimulationCraft уже собраны с нужными патчами, достаточно `npm run setup -- core` и путей SIMC_BINARY, SIMC_ROLE_BINARY, SIMC_PROFILE_DIR в .env.local. В каталоге профилей нужен MID2_Warrior_Fury.simc.

```sh
npm run dev
```

Откройте [Retail](http://127.0.0.1:4173/#retail) или [Forever](http://127.0.0.1:4173/#forever). После изменения компонентов дождитесь сообщения о сборке и обновите страницу. При изменении серверного кода процесс перезапускается, поэтому активный расчёт может прерваться. После изменения Go или нативного ядра остановите сервер и запустите `npm run setup -- core`. Для запуска без отслеживания изменений есть `npm start`.

## Импорт и цены

На машине с запущенным dev-контейнером Gildra `wowarcana-dev-forever-market-1` достаточно добавить в приватный `.env.local` строку `VIDARR_GILDRA_DEV=1` и перезапустить `npm run dev`. Нужен доступ к Docker. В этом режиме Vidarr получает временный токен приложения Blizzard через `docker exec` и обновляет его по истечении срока действия. Секрет приложения остаётся в контейнере. Локальные запросы расходуют квоту приложения Gildra. Уберите `VIDARR_CHARACTER`, `VIDARR_MARKET` и `VIDARR_FOREVER_MARKET`, если хотите загружать все данные через API. При недоступном контейнере отключите этот режим.

Для работы без контейнера Gildra создайте в корне приватный файл `.env.local` и задайте собственные ключи приложения Blizzard. Для получения токена сервер использует client credentials.

```dotenv
BATTLENET_CLIENT_ID=
BATTLENET_CLIENT_SECRET=
```

- **Retail**. Введите регион, slug игрового мира и имя открытого персонажа. После импорта можно сохранить JSON через форму и загрузить его повторно. Альтернатива — файл с полями region и armory в формате [BattleNetSimulationSnapshot](apps/web/lib/wow/battleNetCharacterDetails.ts). Текст /simc не является снимком Battle.net. Для аукциона выберите специализацию нанесения урона. Вкладка подземелий и рейдов использует также данные текущего сезона Raidbots и Blizzard.
- **Forever**. Выберите загрузку своего профиля WoWSims JSON. В той же форме доступны сумки, банк, аукцион EU Normal, добыча, настройки боя и ротации. Без ключей можно запустить подбор добычи на импортированном профиле. Симуляции проходят заново в локальных процессах.

### Работа с файлами без запросов свежих цен

Дополнительные переменные в `.env.local` задают пути к файлам JSON или JSON.GZ. Указывайте только существующие файлы. Для новейших цен удалите соответствующие переменные и перезапустите сервер.

```dotenv
VIDARR_CHARACTER=.artifacts/character.json
VIDARR_MARKET=.artifacts/retail-market.json.gz
VIDARR_FOREVER_MARKET=.artifacts/forever-market.json.gz
VIDARR_HOUSE=111
VIDARR_FACTION=1
```

Retail читает auctions в формате ответа Blizzard connected-realm и опциональный массив commodities с ценами ресурсов. Для Forever укажите ID дома и его фракцию (1 Альянс, 2 Орда, 3 нейтральная), файл с auctions и для улучшений commodities. Файловый режим предназначен для экспериментов. Он использует время старта локального сценария для проверки цен Retail и локальный срок расчёта Forever. Дата в интерфейсе Retail в этом режиме не подтверждает свежесть рынка. Цена и доступность предмета в игре могут отличаться.

Встроены 4 550 карточек из публичного каталога предметов, 469 карточек добычи и числовые параметры 1 213 контрольных предметов. Файлы в [local](local) не содержат записанных результатов боёв. Данные добычи связаны с таблицами Journal в gear-farm-rewards.json. Каталог ограничен. Обращайте внимание на непроверенные предметы и неполное покрытие в результатах. Для расширения задайте VIDARR_CATALOG с путём к JSON.GZ из пар [summary, entity] или VIDARR_CATALOG_URL с базовым адресом собственного совместимого API /v1/game. Доступность актуальных предметов, иконок и сезонных правил зависит от внешних источников.

Локальный сервер рассчитан на одного пользователя, слушает 127.0.0.1, порт меняется через PORT. Ключи, файлы профилей и состояние в .artifacts не входят в Git. История заданий Forever хранится в локальном SQLite. Не публикуйте эту папку и не выставляйте порт в интернет.

## Проверка локальной сборки

`npm run test:local` собирает обе части, запускает отдельный сервер со временным хранилищем и проверяет маршруты. При установленном WoWSims тест импортирует профиль мага и выполняет реальные бои без ключей Blizzard.

После изменения Rust для Retail пересоберите WebAssembly

```sh
rustup target add wasm32-unknown-unknown
RUSTFLAGS="--remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=/cargo --remap-path-prefix=$PWD=/vidarr" sh packages/gear-core/build.sh "$PWD/standalone" wasm
npm run test:local
```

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

Vidarr содержит только модули, нужные для Gear Picker. Вместо авторизации сайта используется локальная сессия. Общие аккаунты, оболочка сайта и деплой не входят в проект. [Проба каталога](integrations/gildra/auction-live-probe/main.go) предназначена для исходного Go-модуля Gildra и для запуска Vidarr не требуется.

Вспомогательные модули каталога, переменных окружения, источников добычи и графики сокращены до потребностей подбора. Пути сохранены для сопоставления с исходной версией. Условия использования приведены в [LICENSE](LICENSE) и [NOTICE](NOTICE).
