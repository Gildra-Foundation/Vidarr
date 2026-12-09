# Проверка четырёх предметов правой руки на DEV

Выпуск fbfd10aa1. Установленный WoWSims 3e8c0ec07 не полностью учитывает Soul Breaker и Ebon Hilt of Marduk. Для этих предметов использованы три набора из [декабрьской проверки](gear-dev-remaining.md). Зафиксированы контрольные суммы, версия движка и совпадение запросов. При включённых эффектах в WoWSims 9d41fb062 результаты изменились только в шести атакующих ротациях. Такая замена во втором симуляторе не разрешена для этих профилей. Для Gahz'rilla Fang проверены только неподвижные ротации. Модель накопления зарядов при движении не подтверждена.

Для повторения нужны переменные, инструменты и сборки ref, attack, probe из [инструкции для правой руки](gear-trigger-dev.md) и новый каталог OUT. DECEMBER указывает на распакованный архив forever-december-review-dev.

```sh
set -eu
s=scripts/forever-auction
mkdir -p "$OUT"
for task in hybrid soul; do
    primary=events
    native=native
    if [ "$task" = soul ]; then
        primary=soul-primary
        native=soul-native
    fi
    python3 "$s/verify_conditional_events.py" "--$task" --database "$DB" --reference "$REF" --probe "$ATTACK" --output "$OUT/$primary.jsonl"
    python3 "$s/verify_conditional_native.py" "--$task" --database "$DB" --bundle "$ENGINE" --probe "$PROBE" --output "$OUT/$native.jsonl"
done
python3 "$s/export_hybrid.py" "$OUT" "$DECEMBER"
cmp "$OUT/table.json" "$s/native-hybrid.json"
python3 "$s/verify_trigger_matrix.py" --additional --database "$DB" --bundle "$ENGINE" --folder "$OUT"
python3 "$s/verify_trigger_search.py" --additional "$OUT" --database "$DB" --bundle "$REF"
```

В OUT скопировать каталог before из отчёта forever-hybrid-dev. Исходные ответы получены в версии 40fa3fad8. На DEV версии fbfd10aa1 выполнить повторный прогон.

```sh
python3 "$s/verify_mainhand_replay.py" --additional --database "$DB" --bundle "$ENGINE" --folder "$OUT"
python3 "$s/verify_trigger_search.py" --additional "$OUT/after"
python3 "$s/verify_mainhand_replay.py" --additional --database "$DB" --bundle "$ENGINE" --folder "$OUT" --revision "$(git rev-parse fbfd10aa1)"
cmp "$OUT/preview.json" "$OUT/replay.json"
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --mainhand-events
PYTHONPATH=scripts python3 -c 'from pathlib import Path; import sys,gear_hybrid_audit; gear_hybrid_audit.audit(Path(sys.argv[1]))' "$REPORT"
```

REPORT указывает на распакованный архив forever-hybrid-dev. В файлах release-sim.json, comparison-sim.json и disabled-sim.json сохранены исходные данные декабрьского сравнения без изменений.
