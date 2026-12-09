# Ульдаман и проверка выстрелов на DEV

Выпуск 40fa3fad8. Для White Obsidian Wand, Galgann's Fireblaster, Naga Heartpiercer и Stoneshatter проверены только ротации без выстрелов. Для Dreadfrost Saber проверены ротации без атак правой рукой. Изменение цели, исходного профиля или предмета требует повторного измерения.

Исходные данные и зависимости описаны в [предыдущем этапе](gear-trigger-dev.md). Использовать новый пустой OUT. Для диагностической сборки WoWSims нужен вариант из этого выпуска, где установлены две отдельные копии Stoneshatter без срабатывания. У второй копии удалён один процент меткости дальнего боя. Попытки вычесть меткость через общие настройки персонажа не дали различимого контрольного результата. В таблицу вошёл эксперимент с копиями и дополнительным контролем охотника без первых 14 предметов.

```sh
set -eu
s=scripts/forever-auction
mkdir -p "$OUT"
sh "$s/reference/test-shots.sh" "$WOWSIMS"
sh "$s/reference/build.sh" "$WOWSIMS" "$OUT/ref" --effect-control
sh "$s/reference/build.sh" "$WOWSIMS" "$OUT/attack" --attack-control
sh "$s/build-engine.sh" "$FOREVERSIMS" "$OUT/probe" --ranged-control
sh "$s/build-engine.sh" "$FOREVERSIMS" "$OUT/melee" --melee-control
python3 "$s/verify_conditional_events.py" --ranged --database "$DB" --reference "$OUT/ref" --probe "$OUT/attack" --output "$OUT/events.jsonl"
python3 "$s/verify_stoneshatter.py" --database "$DB" --reference "$OUT/ref" --folder "$OUT"
python3 "$s/verify_shot_native.py" --database "$DB" --bundle "$ENGINE" --probe "$OUT/probe" --folder "$OUT"
python3 "$s/verify_conditional_native.py" --saber --database "$DB" --bundle "$ENGINE" --probe "$OUT/melee" --output "$OUT/saber.jsonl"
python3 "$s/export_shots.py" "$OUT"
cmp "$OUT/table.json" "$s/native-shots.json"
python3 "$s/verify_wand_search.py" "$OUT" --database "$DB" --bundle "$OUT/ref"
```

Скопировать каталог before из отчёта forever-shots-dev в OUT. Первоначальный прогон выполнен на 1d08781f8 командой verify_wand_search.py с аргументом "$OUT/before". На DEV версии 40fa3fad8 повторить следующие проверки.

```sh
python3 "$s/verify_shot_replay.py" --database "$DB" --bundle "$ENGINE" --folder "$OUT"
python3 "$s/verify_wand_search.py" "$OUT/after"
python3 "$s/verify_shot_replay.py" --database "$DB" --bundle "$ENGINE" --folder "$OUT" --revision "$(git rev-parse 40fa3fad8)"
cmp "$OUT/preview.json" "$OUT/replay.json"
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --white-obsidian
PYTHONPATH=scripts python3 -c 'from pathlib import Path; import sys,gear_shot_audit; gear_shot_audit.audit(Path(sys.argv[1]))' "$REPORT"
```

REPORT указывает на распакованный архив forever-shots-dev. Измерения хранятся отдельно от скриншотов. В браузере проверен маг на двух языках и двух размерах окна, через API также проверены жрец и чернокнижник.
