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

В [таблице соответствия](commits.tsv) 1 983 ревизии. Для перехода к старому коду возьмите SHA из второго столбца и выполните `git show SHA:путь`. Для защиты приватных данных сообщения, авторы и исходные SHA коммитов заменены метаданными импорта. Исходный SHA сохранён в описании каждой ревизии. В 47 версиях документов заменены идентификаторы или локальные пути. Архив сохраняет изменения выбранных файлов. Граф упрощён, четыре технических слияния объединяют боковые линии без подмены итогового дерева master. Исторические версии могут требовать старого окружения Gildra.

## Ротации и повторный расчёт

[Слияние f65e491d19](https://github.com/Gildra-Foundation/Gildra/commit/f65e491d19790a21199a5501722d1d8be1df0347) включает [124 коммита](rotations.tsv). Из 192 затронутых путей 188 совпадают побайтно. В AGENTS.md перенесён раздел Gildra Engine, в assets.ts оставлены функции для подбора, в gearFarm/runner.ts сохранена локальная ссылка на портрет, в docs/gear-farm-planner.md обезличено имя. В тесте поиска аукциона отдельно переданы зависимости нового обработчика в изолированное окружение.

Проверки на локальных данных прошли для обеих сборок Rust, Go, 63 проверок WebAssembly, 17 наборов планировщика и 8 сценариев ротаций. Из 463 тестов Python 12 пропущены, остальные прошли. Для последних восьми сценариев после сборки ядра с переменными из корневого README используйте `npm run test:rotations`. Проверки надёжности полного сайта, реальные игровые профили и выкладка не запускались в рамках этого переноса.

Из Windows-ветки взяты интеграция локального планировщика и Go-воркер. Собраны пакет Node и gear-desktop-engine для Windows x64. При отсутствии серверного токена предварительная загрузка рынка пропускается, цены запрашиваются через мост по мере необходимости. Полноценный клиент, медиаплеер, установщик и обновления сюда не входят. Запуск на Windows не проверялся.

## Пути, оставшиеся только в истории

Ссылки открывают одну из сохранённых версий по исходному пути. Некоторые модули впоследствии переехали или были заменены.

- [app/api/wow/gear-candidates/route.ts](https://github.com/Gildra-Foundation/Vidarr/blob/8324d271bfb9979a06b9a19d8e1e6817e2d39a5b/app/api/wow/gear-candidates/route.ts)
- [app/api/wow/gear-simulation/route.ts](https://github.com/Gildra-Foundation/Vidarr/blob/8324d271bfb9979a06b9a19d8e1e6817e2d39a5b/app/api/wow/gear-simulation/route.ts)
- [apps/gear-desktop/windows/LocalPlanner.cs](https://github.com/Gildra-Foundation/Vidarr/blob/356a1d60723d7379baab8aad2c816cd786a2aa42/apps/gear-desktop/windows/LocalPlanner.cs)
- [apps/gear-desktop/windows/local-transport.js](https://github.com/Gildra-Foundation/Vidarr/blob/356a1d60723d7379baab8aad2c816cd786a2aa42/apps/gear-desktop/windows/local-transport.js)
- [apps/gear-desktop/windows/read-data.js](https://github.com/Gildra-Foundation/Vidarr/blob/356a1d60723d7379baab8aad2c816cd786a2aa42/apps/gear-desktop/windows/read-data.js)
- [apps/web/components/wow/audit/AuctionProgress.tsx](https://github.com/Gildra-Foundation/Vidarr/blob/ab6bce431dfcc2fb45ad25ee219a76b0d8536a7c/apps/web/components/wow/audit/AuctionProgress.tsx)
- [apps/web/components/wow/audit/CharacterGearOptimizer.tsx](https://github.com/Gildra-Foundation/Vidarr/blob/9a98cabcfdaa5684c934925028d5c08f24efb0ab/apps/web/components/wow/audit/CharacterGearOptimizer.tsx)
- [apps/web/components/wow/audit/characterGearOptimizer.module.css](https://github.com/Gildra-Foundation/Vidarr/blob/4847c9b0146ad3e8e3845ae78cbf8af770bdee81/apps/web/components/wow/audit/characterGearOptimizer.module.css)
- [apps/web/components/wow/combat/CombatComparison.tsx](https://github.com/Gildra-Foundation/Vidarr/blob/7168c4d2ebabdf108b3c92ce64fc9d7b373257f1/apps/web/components/wow/combat/CombatComparison.tsx)
- [apps/web/components/wow/combat/CombatEditor.tsx](https://github.com/Gildra-Foundation/Vidarr/blob/7168c4d2ebabdf108b3c92ce64fc9d7b373257f1/apps/web/components/wow/combat/CombatEditor.tsx)
- [apps/web/components/wow/combat/combat.module.css](https://github.com/Gildra-Foundation/Vidarr/blob/a9a3ff4d927c522cdf4ab685eb22e8589fd2bfa5/apps/web/components/wow/combat/combat.module.css)
- [apps/web/components/wow/combat/combatCopy.ts](https://github.com/Gildra-Foundation/Vidarr/blob/7168c4d2ebabdf108b3c92ce64fc9d7b373257f1/apps/web/components/wow/combat/combatCopy.ts)
- [apps/web/lib/wow/auctionGearEnhancementCandidates.ts](https://github.com/Gildra-Foundation/Vidarr/blob/4281caeb6ae4312ee464d05bbd0cc0e951603ab1/apps/web/lib/wow/auctionGearEnhancementCandidates.ts)
- [apps/web/lib/wow/gearFarm/endgame.ts](https://github.com/Gildra-Foundation/Vidarr/blob/6c8296022a96214ba24be0598280fac07f12e3e7/apps/web/lib/wow/gearFarm/endgame.ts)
- [apps/web/scripts/test-gear-farm-endgame.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/6c8296022a96214ba24be0598280fac07f12e3e7/apps/web/scripts/test-gear-farm-endgame.mjs)
- [apps/web/tests/auction/completion/socket-candidates.test.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/4281caeb6ae4312ee464d05bbd0cc0e951603ab1/apps/web/tests/auction/completion/socket-candidates.test.mjs)
- [apps/web/tests/auction/performance/interleaving.test.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/a1b14a0803803059b62868a1f9f8d1b481f0d2bb/apps/web/tests/auction/performance/interleaving.test.mjs)
- [apps/web/tests/auction/performance/lifecycle.test.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/a1b14a0803803059b62868a1f9f8d1b481f0d2bb/apps/web/tests/auction/performance/lifecycle.test.mjs)
- [apps/web/tests/farm-upgrades/api-contract.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/6c8296022a96214ba24be0598280fac07f12e3e7/apps/web/tests/farm-upgrades/api-contract.mjs)
- [backend/cmd/auction-live-probe/main.go](https://github.com/Gildra-Foundation/Vidarr/blob/17ce09b749967ca15d560147c6c56ff4866d63fd/backend/cmd/auction-live-probe/main.go)
- [backend/internal/rotationlab/process_other.go](https://github.com/Gildra-Foundation/Vidarr/blob/356a1d60723d7379baab8aad2c816cd786a2aa42/backend/internal/rotationlab/process_other.go)
- [backend/internal/rotationlab/process_windows.go](https://github.com/Gildra-Foundation/Vidarr/blob/356a1d60723d7379baab8aad2c816cd786a2aa42/backend/internal/rotationlab/process_windows.go)
- [components/wow/audit/CharacterGearOptimizer.tsx](https://github.com/Gildra-Foundation/Vidarr/blob/b5e81a7ee92ecc62794f816797bd04b44b66a95f/components/wow/audit/CharacterGearOptimizer.tsx)
- [components/wow/audit/characterGearOptimizer.module.css](https://github.com/Gildra-Foundation/Vidarr/blob/e263934e6fc3c04de32c2875be8ee85f6330e09d/components/wow/audit/characterGearOptimizer.module.css)
- [components/wow/gear/GearOptimizerPage.tsx](https://github.com/Gildra-Foundation/Vidarr/blob/8324d271bfb9979a06b9a19d8e1e6817e2d39a5b/components/wow/gear/GearOptimizerPage.tsx)
- [components/wow/gear/gearOptimizerPage.module.css](https://github.com/Gildra-Foundation/Vidarr/blob/f75c574529c8fe2b1c60b9249e97fda628278841/components/wow/gear/gearOptimizerPage.module.css)
- [lib/wow/gearCandidateRepository.ts](https://github.com/Gildra-Foundation/Vidarr/blob/0eb8860580c4b4f090602cf09e5f4864772f7d87/lib/wow/gearCandidateRepository.ts)
- [lib/wow/gearCandidates.ts](https://github.com/Gildra-Foundation/Vidarr/blob/8324d271bfb9979a06b9a19d8e1e6817e2d39a5b/lib/wow/gearCandidates.ts)
- [lib/wow/gearSimulation.ts](https://github.com/Gildra-Foundation/Vidarr/blob/8324d271bfb9979a06b9a19d8e1e6817e2d39a5b/lib/wow/gearSimulation.ts)
- [scripts/auction-combat/prune/test_calibrate.py](https://github.com/Gildra-Foundation/Vidarr/blob/7d2d9cd9a6d9ae2270aa8493207002a72b1cb7ec/scripts/auction-combat/prune/test_calibrate.py)
- [scripts/audit-wow-gear-candidates.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/8324d271bfb9979a06b9a19d8e1e6817e2d39a5b/scripts/audit-wow-gear-candidates.mjs)
- [scripts/qa-character-gear-optimizer.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/8324d271bfb9979a06b9a19d8e1e6817e2d39a5b/scripts/qa-character-gear-optimizer.mjs)
- [scripts/qa-gear-simulation-live.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/8324d271bfb9979a06b9a19d8e1e6817e2d39a5b/scripts/qa-gear-simulation-live.mjs)
- [scripts/test-gear-candidates.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/8324d271bfb9979a06b9a19d8e1e6817e2d39a5b/scripts/test-gear-candidates.mjs)
- [scripts/test-gear-simulation.mjs](https://github.com/Gildra-Foundation/Vidarr/blob/8324d271bfb9979a06b9a19d8e1e6817e2d39a5b/scripts/test-gear-simulation.mjs)
