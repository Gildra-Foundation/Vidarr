# Сверка веток и истории Gear Picker

Срез Gildra за 21 декабря 2026 года. Рабочая версия Vidarr — [6ec3e101](https://github.com/Gildra-Foundation/Vidarr/commit/6ec3e101). [История Gear Picker](https://github.com/Gildra-Foundation/Vidarr/tree/history/gear-picker) хранится отдельной веткой. Для разработки используйте main.

## Источники и границы

| Ветка Gildra | Проверенный коммит |
| --- | --- |
| master | `f65e491d19790a21199a5501722d1d8be1df0347` |
| dev | `6e6b13d422f688d16d8d1e237bb84f3d9ac72364` |
| feat/gildra-engine-rotations | `6e6b13d422f688d16d8d1e237bb84f3d9ac72364` |
| desktop/gear-planner-windows | `ca2d6382430a41e5260ce3933b40cb9b58a0e618` |

Проверены 16 локальных веток, 4 ветки GitHub, 29 вершин PR, доступные теги, резервные ссылки, reflog и оставшиеся локальные коммиты. В выборке 9 132 уникальных коммита. Отбор по путям компонентов подбора и их прежним именам охватил 1 840 путей и 5 962 исходные версии файлов. Проверено наличие всех выбранных версий в архиве с учётом обезличивания. Части общих страниц сайта вне этих путей, незакоммиченные правки других задач, сессии, приватные данные и оболочка Windows исключены.

В [таблице соответствия](commits.tsv) 1 983 ревизии. Для перехода к старому коду возьмите SHA из второго столбца и выполните `git show SHA:путь`. Автор и коммитер импорта в Vidarr — Shpuntyara. Для сверки оригинального авторства используйте первый столбец таблицы и журнал Gildra. Исходный SHA сохранён в описании каждой ревизии. В 47 версиях документов заменены идентификаторы или локальные пути. Архив сохраняет изменения выбранных файлов. Граф упрощён, четыре технических слияния объединяют боковые линии без подмены итогового дерева master. Исторические версии могут требовать старого окружения Gildra.

## Ротации и повторный расчёт

[Слияние f65e491d19](https://github.com/Gildra-Foundation/Gildra/commit/f65e491d19790a21199a5501722d1d8be1df0347) включает [124 коммита](rotations.tsv). Из 192 затронутых путей 188 совпадают побайтно. В AGENTS.md перенесён раздел Gildra Engine, в assets.ts оставлены функции для подбора, в gearFarm/runner.ts сохранена локальная ссылка на портрет, в docs/gear-farm-planner.md обезличено имя. В тесте поиска аукциона отдельно переданы зависимости нового обработчика в изолированное окружение.

Проверки на локальных данных прошли для обеих сборок Rust, Go, 63 проверок WebAssembly, 17 наборов планировщика и 8 сценариев ротаций. Из 463 тестов Python 12 пропущены, остальные прошли. Для последних восьми сценариев после сборки ядра с переменными из корневого README используйте `npm run test:rotations`. Проверки надёжности полного сайта, реальные игровые профили и выкладка не запускались в рамках этого переноса.

Из Windows-ветки взяты интеграция локального планировщика и Go-воркер. Собраны пакет Node и gear-desktop-engine для Windows x64. При отсутствии серверного токена предварительная загрузка рынка пропускается, цены запрашиваются через мост по мере необходимости. Полноценный клиент, медиаплеер, установщик и обновления сюда не входят. Запуск на Windows не проверялся.

## Пути, оставшиеся только в истории

Ссылки открывают одну из сохранённых версий по исходному пути. Некоторые модули впоследствии переехали или были заменены.

- [app/api/wow/gear-candidates/route.ts](https://github.com/Gildra-Foundation/Vidarr/blob/4d2475862a244c18e382bc62f693d76c92ec2f5f/app/api/wow/gear-candidates/route.ts)
- [app/api/wow/gear-simulation/route.ts](https://github.com/Gildra-Foundation/Vidarr/blob/4d2475862a244c18e382bc62f693d76c92ec2f5f/app/api/wow/gear-simulation/route.ts)
- [apps/gear-desktop/windows/LocalPlanner.cs](https://github.com/Gildra-Foundation/Vidarr/blob/52928ef0ca67e4797c65a8a771aa29e16ee38a57/apps/gear-desktop/windows/LocalPlanner.cs)
- [apps/gear-desktop/windows/local-transport.js](https://github.com/Gildra-Foundation/Vidarr/blob/52928ef0ca67e4797c65a8a771aa29e16ee38a57/apps/gear-desktop/windows/local-transport.js)
- [apps/gear-desktop/windows/read-data.js](https://github.com/Gildra-Foundation/Vidarr/blob/52928ef0ca67e4797c65a8a771aa29e16ee38a57/apps/gear-desktop/windows/read-data.js)
- [apps/web/components/wow/audit/AuctionProgress.tsx](https://github.com/Gildra-Foundation/Vidarr/blob/4f7aada60061f71a4011dcee0d4449aae936b940/apps/web/components/wow/audit/AuctionProgress.tsx)
- [apps/web/components/wow/audit/CharacterGearOptimizer.tsx](https://github.com/Gildra-Foundation/Vidarr/blob/23d104a7477609472d8d8d37c338688ed513c04b/apps/web/components/wow/audit/CharacterGearOptimizer.tsx)
- [apps/web/components/wow/audit/characterGearOptimizer.module.css](https://github.com/Gildra-Foundation/Vidarr/blob/a05736cc7abf8b196b5a71028d53113e1ce35594/apps/web/components/wow/audit/characterGearOptimizer.module.css)
- [apps/web/components/wow/combat/CombatComparison.tsx](https://github.com/Gildra-Foundation/Vidarr/blob/66ddfe4f53ddb64234eb84aeefb12a8c873aa0c9/apps/web/components/wow/combat/CombatComparison.tsx)
- [apps/web/components/wow/combat/CombatEditor.tsx](https://github.com/Gildra-Foundation/Vidarr/blob/66ddfe4f53ddb64234eb84aeefb12a8c873aa0c9/apps/web/components/wow/combat/CombatEditor.tsx)
- [apps/web/components/wow/combat/combat.module.css](https://github.com/Gildra-Foundation/Vidarr/blob/f278c78d35d33788e21899c0c4b0780af73de690/apps/web/components/wow/combat/combat.module.css)
- [apps/web/components/wow/combat/combatCopy.ts](https://github.com/Gildra-Foundation/Vidarr/blob/66ddfe4f53ddb64234eb84aeefb12a8c873aa0c9/apps/web/components/wow/combat/combatCopy.ts)
- [apps/web/lib/wow/auctionGearEnhancementCandidates.ts](https://github.com/Gildra-Foundation/Vidarr/blob/118c23a62ac400e3d8f526ee88e9ab3ca3445342/apps/web/lib/wow/auctionGearEnhancementCandidates.ts)
- [apps/web/lib/wow/gearFarm/endgame.ts](https://github.com/Gildra-Foundation/Vidarr/blob/3dbc5efa851b3772d531c7c58b2aea325bd2920e/apps/web/lib/wow/gearFarm/endgame.ts)
- [apps/web/scripts/test-gear-farm-endgame.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/3dbc5efa851b3772d531c7c58b2aea325bd2920e/apps/web/scripts/test-gear-farm-endgame.mjs)
- [apps/web/tests/auction/completion/socket-candidates.test.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/118c23a62ac400e3d8f526ee88e9ab3ca3445342/apps/web/tests/auction/completion/socket-candidates.test.mjs)
- [apps/web/tests/auction/performance/interleaving.test.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/1a5483b2d31f415f5557e666986dff58f594cd62/apps/web/tests/auction/performance/interleaving.test.mjs)
- [apps/web/tests/auction/performance/lifecycle.test.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/1a5483b2d31f415f5557e666986dff58f594cd62/apps/web/tests/auction/performance/lifecycle.test.mjs)
- [apps/web/tests/farm-upgrades/api-contract.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/3dbc5efa851b3772d531c7c58b2aea325bd2920e/apps/web/tests/farm-upgrades/api-contract.mjs)
- [backend/cmd/auction-live-probe/main.go](https://github.com/Gildra-Foundation/Vidarr/blob/674cdc7f063b8f3930f697fa27d9213f5d23f256/backend/cmd/auction-live-probe/main.go)
- [backend/internal/rotationlab/process_other.go](https://github.com/Gildra-Foundation/Vidarr/blob/52928ef0ca67e4797c65a8a771aa29e16ee38a57/backend/internal/rotationlab/process_other.go)
- [backend/internal/rotationlab/process_windows.go](https://github.com/Gildra-Foundation/Vidarr/blob/52928ef0ca67e4797c65a8a771aa29e16ee38a57/backend/internal/rotationlab/process_windows.go)
- [components/wow/audit/CharacterGearOptimizer.tsx](https://github.com/Gildra-Foundation/Vidarr/blob/9e4fc4327f9d768bb42a05079a8cffa1e4a725f6/components/wow/audit/CharacterGearOptimizer.tsx)
- [components/wow/audit/characterGearOptimizer.module.css](https://github.com/Gildra-Foundation/Vidarr/blob/ba76894e574ea108546fa75e8b5a900d4b4ced1f/components/wow/audit/characterGearOptimizer.module.css)
- [components/wow/gear/GearOptimizerPage.tsx](https://github.com/Gildra-Foundation/Vidarr/blob/4d2475862a244c18e382bc62f693d76c92ec2f5f/components/wow/gear/GearOptimizerPage.tsx)
- [components/wow/gear/gearOptimizerPage.module.css](https://github.com/Gildra-Foundation/Vidarr/blob/19a5c4b1bd1220e72503f9d5f74d6e8d53fdafca/components/wow/gear/gearOptimizerPage.module.css)
- [lib/wow/gearCandidateRepository.ts](https://github.com/Gildra-Foundation/Vidarr/blob/daf99127c7ed348bd65c01678674dea221ea0b69/lib/wow/gearCandidateRepository.ts)
- [lib/wow/gearCandidates.ts](https://github.com/Gildra-Foundation/Vidarr/blob/4d2475862a244c18e382bc62f693d76c92ec2f5f/lib/wow/gearCandidates.ts)
- [lib/wow/gearSimulation.ts](https://github.com/Gildra-Foundation/Vidarr/blob/4d2475862a244c18e382bc62f693d76c92ec2f5f/lib/wow/gearSimulation.ts)
- [scripts/auction-combat/prune/test_calibrate.py](https://github.com/Gildra-Foundation/Vidarr/blob/15385f8ac49510d2652bc71f6ffa655384586750/scripts/auction-combat/prune/test_calibrate.py)
- [scripts/audit-wow-gear-candidates.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/4d2475862a244c18e382bc62f693d76c92ec2f5f/scripts/audit-wow-gear-candidates.mjs)
- [scripts/qa-character-gear-optimizer.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/4d2475862a244c18e382bc62f693d76c92ec2f5f/scripts/qa-character-gear-optimizer.mjs)
- [scripts/qa-gear-simulation-live.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/4d2475862a244c18e382bc62f693d76c92ec2f5f/scripts/qa-gear-simulation-live.mjs)
- [scripts/test-gear-candidates.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/4d2475862a244c18e382bc62f693d76c92ec2f5f/scripts/test-gear-candidates.mjs)
- [scripts/test-gear-simulation.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/4d2475862a244c18e382bc62f693d76c92ec2f5f/scripts/test-gear-simulation.mjs)
