# Выкладка улучшений подбора Gildra

16 ноября 2026, UTC. Деплой выполнен успешно.

- Автор и коммиттер: Player, подтверждено GitHub API.
- Коммит: `6c17b27ac9fe3e9a1cbab31e77f45f8cb37f507f`.
- PR: https://github.com/Gildra-Foundation/Gildra/pull/7 — merged.
- Production revision: `37f3cfbea1ea7374b9d0b8efef11e8b8cdb76e86`.
- CI: https://github.com/Gildra-Foundation/Gildra/actions/runs/43906055256 — success.
- Deploy: https://github.com/Gildra-Foundation/Gildra/actions/runs/43907974570 — success.
- Web image: `ghcr.io/gildra-foundation/gildra-web@sha256:33a0f34e60f424d6d9a7ce5cb89bacda3c79de3031ed9a8e6f5f8d014fb24962`.

Артефакт CI, running Docker image и current-release.env совпадают. Штатный deploy выбрал режим web. Миграции не выполнялись. Перед выкладкой проверены здоровые сервисы, manifest отката и существующая backup-запись restoreVerified/sourceRestoreMatch=true (light restore от 14 ноября). Предыдущий web digest: `353c80209ae52d3e337c2cd82dfa0265a13b1f5cf881212dcf2b686829e5042b`.

Проверки: 17 локальных наборов подбора; все CI jobs; штатные live smoke routes. После выкладки браузерные публичные проверки 8/8: RU/EN, 390/1440 px, без ошибок страницы, сломанных изображений, неудачных ресурсов и горизонтального переполнения. Farm/auction API корректно требуют вход (401), cross-site farm GET запрещён (403). Новый POST-only shopping endpoint отвечает 405 на GET вместо прежнего 404. API livez/readyz — ok, web healthy, рестартов 0.

Полный подбор под авторизованным аккаунтом не проверен: доступной пользовательской браузерной сессии нет. Пользователь согласился выполнить эту проверку после сообщения о выкладке. Для проверки: открыть своего персонажа, запустить подбор, обновить страницу во время расчёта, проверить восстановление и результат; выбрать альтернативу и сверить цену/DPS/список покупок; обновить доступность лотов.

Ограничения реализации сохранены: farm jobs хранятся в памяти процесса; точные endgame-награды не предлагаются при отсутствии проверенной boss/key-to-rank mapping.
