# Forever · одноручные топоры разбойника

[Blizzard, 7 октября 2026](https://worldofwarcraft.blizzard.com/en-us/news/24310968/world-of-warcraft-forever-explorando-a-fundo-as-classes-ladino-e-bruxo) подтверждает правило. У WoWSims в ui/sim/player/classes/capabilities_auto_gen.ts для разбойника указан Axe без двух рук. В ForeverSims ea291ead6 таблица engine-rs/data/engine_data.json пропускает этот тип. Исправление ограничено одноручными предметами, подходящей рукой и классом. Для других типов оружия действуют обычные ограничения движка.

Сборка 8676d3cd0 включает исправление в отдельном режиме --axe-dev, вместе с предыдущими изменениями реликвий и аксессуаров. Режим --axe-control добавляет датчики фактического размещения и атак. При несовпадении AXE-REVISION, предмета, комплекта, результата или профиля подтверждённое сравнение недоступно.

## Повтор

Для OLD использовать предыдущую сборку --relic-dev. NATIVE_SRC содержит исходники ForeverSims. Каталог REF содержит score и score-effect из сборки --pair-control. Параметры DB, OUT и REVISION обозначают закреплённый каталог, новый каталог отчёта и текущую версию сервиса DEV.

```sh
set -eu
s=scripts/forever-auction
mkdir -p "$OUT"
sh "$s/build-engine.sh" "$NATIVE_SRC" "$OUT/engine" --axe-dev
sh "$s/build-engine.sh" "$NATIVE_SRC" "$OUT/probe" --axe-control
python3 "$s/verify_rogue_axes.py" --database "$DB" --old "$OLD" --bundle "$OUT/engine" --probe "$OUT/probe" --folder "$OUT"
python3 "$s/verify_axe_controls.py" --database "$DB" --bundle "$OUT/engine" --probe "$OUT/probe" --reference "$REF" --folder "$OUT/controls"
python3 "$s/verify_axe_primary.py" --database "$DB" --bundle "$REF" --report "$OUT/direct.jsonl"
python3 "$s/verify_axes_replay.py" --database "$DB" --bundle "$OUT/engine" --report "$OUT/replay.json"
python3 "$s/verify_axe_search.py" "$OUT/rank" --database "$DB" --bundle "$REF"
python3 "$s/verify_axe_search.py" "$OUT/after" --revision "$REVISION"
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --rogue-axes
```

Девять измерений обычных топоров расширяют уже известные предметы. Четыре новых предмета добавляют ещё девять сочетаний. Проверки Guardian’s Dualblade и Rock Sentinel Slicer ограничены охотником и шаманом без атак ближнего боя, Painwalker Buckler проверен на воине без входящего урона. Снятие шкур у Grizzle’s Skinner в бою не моделируется. Для четырёх предметов активная защита под ударами противника не проверена.
