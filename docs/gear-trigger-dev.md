# Проверка срабатываний в правой руке

Выпуск DEV 1d08781f8 рассчитан на исходный каталог 928 предметов. Проверка применима к конкретным ротациям, комплектам и цели. Условные характеристики для нежити не переносятся на драконидов. Для Веномспиттера отдельно действует проверка комплекта. Попытка изменить одновременно обе руки не проходит через эту таблицу.

## Повторное измерение

Запуск из корня проекта в пустом каталоге результатов. Переменные ниже указывают на базу каталога, рабочие копии WoWSims и ForeverSims закреплённых ревизий, обычную сборку ForeverSims с исправлениями Hand of Justice и Second Wind и каталог результатов. Нужны Go и Rust из среды сборки проекта.

```sh
set -eu
s=scripts/forever-auction
mkdir -p "$OUT"
sh "$s/reference/build.sh" "$WOWSIMS" "$OUT/ref" --effect-control
sh "$s/reference/build.sh" "$WOWSIMS" "$OUT/attack" --attack-control
sh "$s/reference/build.sh" "$WOWSIMS" "$OUT/defense" --defense-control
sh "$s/reference/build.sh" "$WOWSIMS" "$OUT/stats" --stat-control
sh "$s/build-engine.sh" "$FOREVERSIMS" "$OUT/probe" --melee-control
python3 "$s/verify_conditional_events.py" --database "$DB" --reference "$OUT/ref" --probe "$OUT/attack" --output "$OUT/events.jsonl"
python3 "$s/verify_cast_procs.py" --database "$DB" --probe "$OUT/defense/score-defense" --folder "$OUT"
python3 "$s/verify_fist_armor.py" --database "$DB" --bundle "$ENGINE" --stats "$OUT/stats" --folder "$OUT"
python3 "$s/verify_conditional_native.py" --database "$DB" --bundle "$ENGINE" --probe "$OUT/probe" --output "$OUT/native.jsonl"
python3 "$s/export_conditional_events.py" --database "$DB" --folder "$OUT"
cmp "$OUT/table.json" "$s/native-conditional-events.json"
python3 "$s/verify_trigger_matrix.py" --database "$DB" --bundle "$ENGINE" --folder "$OUT"
python3 "$s/verify_trigger_search.py" "$OUT" --database "$DB" --bundle "$OUT/ref"
```

## Сверка на DEV

Сохранить исходные ответы версии cf613b0e1 в before. Для повторной проверки после обновления взять этот каталог из отчёта. Модуль verify_mainhand_replay проверяет исходную ревизию, полный перебор, цену, ошибку и источники. В каждом подземелье один из новых кандидатов дополнительно оценивается на отдельном профиле ForeverSims. Эти четыре контрольных предмета не выиграли поиск. Снимки браузера проверяют уже существующий сценарий с занятой левой рукой.

```sh
python3 "$s/verify_mainhand_replay.py" --triggers --database "$DB" --folder "$OUT" --bundle "$ENGINE"
python3 "$s/verify_trigger_search.py" "$OUT/after"
python3 "$s/verify_mainhand_replay.py" --triggers --database "$DB" --folder "$OUT" --bundle "$ENGINE" --revision "$(git rev-parse 1d08781f8)"
cmp "$OUT/preview.json" "$OUT/replay.json"
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --mainhand-events
PYTHONPATH=scripts python3 -c 'from pathlib import Path; import sys,gear_trigger_audit; gear_trigger_audit.audit(Path(sys.argv[1]))' "$REPORT"
```

REPORT указывает на распакованный архив forever-trigger-dev. В нём также хранятся входные таблицы предыдущего этапа, результаты регрессий и три проверки доступности DEV.
