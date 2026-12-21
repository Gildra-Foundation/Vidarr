# Ускорение точного аукционного подбора

Коммит: `c62e7b94ab73592ade2859d964e8defd0ce8d0f5`, автор и коммитер Player.
PR: https://github.com/Gildra-Foundation/Gildra/pull/10.
CI: https://github.com/Gildra-Foundation/Gildra/actions/runs/43937181965.
Статус: PR слит, merge revision `e6edaa47985e8a689ca29bf706f626fa313a52e1`. Production CI: https://github.com/Gildra-Foundation/Gildra/actions/runs/43945347415. Production CI успешно завершён. Полный деплой успешно завершён; аудит каталога, нагрузочные проверки и публичные production paths пройдены. Deploy: https://github.com/Gildra-Foundation/Gildra/actions/runs/43946742210.

Свежая резервная копия проверена: manifest `00000000-0000-0000-0000-000000000000`, schema184, light restore, restoreVerified/sourceRestoreMatch=true, завершено 20:00:03 UTC. Стандартный прогон занял 59 минут, во время резервного копирования прежний релиз и сервисы не изменялись.

Язык менять не требуется: расчёт боя уже выполняет C++ SimulationCraft, worker написан на Go. Ускорение получено за счёт двух независимых однопоточных симуляций на имеющихся двух CPU и более эффективного точного выбора лотов. Количество итераций, точность, native APL и область поиска не сокращены.

Финальная проверка реального HTTP worker: медиана двух разных расчётов 8,031 → 4,513 с (−43,8%), 12/12 запросов успешны, DPS/standard error/sample count совпали точно. Предыдущий повтор дал −36,9%; абсолютное время зависит от нагрузки общего хоста. Это ускорение пакета сравнений, а не замер всего подбора под пользовательским аккаунтом.

Алгоритм распределения лотов: −61–81% времени на тестовых наборах из 16 слотов и сотен лотов. Совпадение результата проверено 720 сравнениями с прежним алгоритмом и 100 независимыми полными переборами.

Встроены ограничение двух процессов, общая очередь для DPS и метаданных, отмена соседнего запроса при ошибке, сохранение успешных измерений и live-проверка capacity перед поиском. Тёплый поиск переживает откат worker с двух процессов на один.

Отдельные отчёты:
- [Реальный native HTTP benchmark](~/Documents/Codex/2026-11-16/new-chat/outputs/auction-native-parallel-performance/report.md)
- [Точное распределение лотов](~/Documents/Codex/2026-11-16/new-chat/outputs/auction-exact-allocation-performance/report.md)
- [Проверка резервной копии и готовности релиза](~/Documents/Codex/2026-11-16/new-chat/outputs/auction-full-release-recovery/report.md)

Укороченный native JSON-отчёт исследован и не внедрён: экономия около 11 мс обработки не ускорила сам трёхсекундный расчёт.

Окончательная локальная проверка коммита: 63/63 набора auction reliability, 17/17 наборов gear planner, 56 performance-проверок (один необязательный timing benchmark пропущен), TypeScript и lint без ошибок. Rotationlab с race detector пройден. Независимое ревью: блокеров нет.

CI завершился успешно. Backend-job пришлось перезапустить отдельно после зависания GitHub checkout до выполнения кода; остальные успешные jobs не запускались повторно. Изменений кода для retry не потребовалось.

Отдельный Vercel preview имеет failure, как и у предыдущего deployed PR9; точная причина этой сторонней preview-сборки не проверена. Собственный CI прошёл на PR и master; штатный OVH workflow завершил выкладку успешно.

Проверка запущенной версии: четыре running image совпадают с артефактами CI и current-release manifest для `e6edaa47985e8a689ca29bf706f626fa313a52e1`. Web/API/worker/scraper healthy, рестартов 0. API livez/readyz OK. GET `/healthz` из web-контейнера по его настроенному worker URL вернул HTTP200 и `X-Gildra-Simulation-Concurrency: 2`.

Web image: `sha256:5a523184970633d358dd8cd667faabb47e45f3dd57506a2867eda0a91e2bed0a`.
Worker image: `sha256:5b51b1b298514498ba6783e256e28e80e096f58bcccc2671abc9312af1accebf`.

После завершения деплоя пройдены 13/13 публичных проверок: 8 браузерных маршрутов RU/EN на 390/1440 px и 5 GET API-проверок. Ошибок страниц, загрузки ресурсов и изображений нет. [Браузерный отчёт](~/Documents/Codex/2026-11-16/new-chat/outputs/gear-planner-live-checks/deployed-exact-2026-11-16T20-27-19-965Z/report.md). [Проверка runtime и образов](~/Documents/Codex/2026-11-16/new-chat/outputs/gildra-auction-exact-runtime.json). Авторизованный подбор не запускался: скорость всего поиска под пользовательским аккаунтом остаётся для пользовательской проверки.
