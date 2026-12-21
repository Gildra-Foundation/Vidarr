## Восстановление здоровья и DPS Forever

В ревизии WoWSims из `coverage.json` у 70 предметов в каталоге есть `hp5`, у 20 есть источник в подземельях. Для старого или нового предмета с этим свойством выдача, список сохранений и сравнение показывают ограничение расчёта. Уведомление зависит от ревизии каталога. Моделирование выживаемости не проверялось.

Дополнительная оценка относится к стандартному профилю ForeverSims. Допускается одна замена. Совпасть должны версия базы, предмет, слот, профиль с заменой, итоговая строка характеристик и результат всех 750 боёв. В контрольном запуске для этой же замены счётчик расхода здоровья должен остаться нулевым. Исходный профиль может отличаться от персонажа WoWSims. У чернокнижника есть расход здоровья, поэтому дополнительный расчёт этих замен отклоняется. Проверки комплектов действуют на обоих профилях.

Для повторения нужны каталоги исходников обеих закреплённых ревизий, обычные сборки `NATIVE` и `REFERENCE` и соответствующий файл базы `DB`. Диагностические сборки предназначены для автономной проверки. Все пути ниже задаются от корня репозитория.

```bash
set -euo pipefail
s=scripts/forever-auction
mkdir -p "$OUT"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/native" --health-control
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/reference" --health-control
measure() {
  local name=$1
  shift
  python3 "$s/verify_regen.py" --bundle "$NATIVE" --database "$DB" --control "$OUT/native" \
    --reference "$OUT/reference" --report "$OUT/$name.json" --specs "$@"
}
measure a druid-balance mage-fire rogue-combat shaman-elemental warrior-fury
measure b hunter-marksmanship paladin-retribution priest-shadow warlock-destruction
python3 "$s/export_regen.py" "$OUT/a.json" "$OUT/b.json" | cmp - "$s/native-regen.json"
python3 "$s/picker_regen.py" "$DB" | cmp - apps/web/data/wow/forever/picker-regen.json
python3 "$s/replay_regen.py" --bundle "$NATIVE" --database "$DB" --report "$OUT/placements.json"
python3 "$s/replay_regen.py" --bundle "$NATIVE" --database "$DB" --report "$OUT/empty-sets.json" --empty-sets
python3 "$s/verify_regen_guards.py" --bundle "$NATIVE" --database "$DB" > "$OUT/guards.json"
FOREVER_DATABASE="$DB" GEAR_REPORT_DIR="$OUT/regression" bash scripts/check-gear-editions.sh
```

Две проверки на DEV используют гостевые сессии. Этап `before` требует исходной версии веб-приложения и воркера. Повторный запуск на обновлённом DEV не заменяет историческую выборку. Для автономной сверки готового распакованного архива достаточно двух последних команд с его путём в `OUT`.

```bash
python3 "$s/verify_regen_search.py" "$OUT/before" --capture before
node apps/web/scripts/verify-gear-effects-dev.mjs "$OUT/ui" --regen --before
python3 "$s/verify_regen_search.py" "$OUT/preview" --before "$OUT/before" --native "$NATIVE" --database "$DB" --reference "$REFERENCE"
# После обновления DEV
python3 "$s/verify_regen_search.py" "$OUT/after" --capture after
python3 "$s/verify_regen_search.py" "$OUT/after" --before "$OUT/before" --native "$NATIVE" --database "$DB" --reference "$REFERENCE" --live
EXPECTED_DEV_WORKER="$WORKER_REV" node apps/web/scripts/verify-gear-effects-dev.mjs "$OUT/ui" --regen
python3 scripts/gear_regen_audit.py "$OUT"
python3 scripts/verify_regen_mutations.py "$OUT"
```
