# Проверка наплечников Highlander

Проверка содержимого распакованного архива запускается из корня репозитория. Переменная REPORT указывает на каталог с report.md. Оба скрипта работают без сети.

```bash
python3 scripts/gear_highland_audit.py "$REPORT"
python3 scripts/verify_highland_mutations.py "$REPORT" | cmp - "$REPORT/mutations.json"
```

Для повторной симуляции нужны исходники WoWSims Forever 3e8c0ec07c76c20a0ca36284ecfc42a236276aa2 и ForeverSims ea291ead6723893c4e491197b2b6eb0fcb7b35a7. Укажите пути в WOWSIMS_SRC и FOREVERSIMS_SRC, базу db.json в FOREVER_DATABASE, новый каталог в OUT. Скрипты сборки применяют диагностические изменения в отдельных временных каталогах. В развёрнутом сервисе используется обычная сборка.

```bash
set -eu
s=scripts/forever-auction
mkdir -p "$OUT"
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/ref" --health-control
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/diag" --health-control
python3 "$s/native_sets.py" --wowsims "$WOWSIMS_SRC"
args=(--database "$FOREVER_DATABASE" --bundle "$OUT/engine")
python3 "$s/verify_highland_sets.py" "${args[@]}" --reference "$OUT/ref" --report "$OUT/sets-new.json"
cmp "$OUT/sets-new.json" "$REPORT/sets-new.json"
for group in a b; do
  if [ "$group" = a ]; then
    specs=(druid-balance mage-fire rogue-combat shaman-elemental warrior-fury)
  else
    specs=(hunter-marksmanship paladin-retribution priest-shadow warlock-destruction)
  fi
  python3 "$s/verify_regen.py" "${args[@]}" --reference "$OUT/ref" --control "$OUT/diag" --report "$OUT/$group.json" --specs "${specs[@]}"
done
python3 "$s/export_regen.py" "$OUT/a.json" "$OUT/b.json" | cmp - "$REPORT/native-regen.json"
python3 "$s/replay_regen.py" "${args[@]}" --report "$OUT/placements.json"
python3 "$s/replay_regen.py" "${args[@]}" --report "$OUT/empty-sets.json" --empty-sets
for name in placements empty-sets; do cmp "$OUT/$name.json" "$REPORT/$name.json"; done
python3 "$s/verify_highland_search.py" "$OUT/preview" --before "$REPORT/before" --native "$OUT/engine" --database "$FOREVER_DATABASE" --reference "$OUT/ref"
cmp "$OUT/preview/replay.json" "$REPORT/preview/replay.json"
GEAR_REPORT_DIR="$OUT/regression" bash scripts/check-gear-editions.sh
```

Следующая часть создаёт гостевые задания на DEV. Для сравнения с архивом нужна указанная в нём версия обработчика. В before лежат результаты предыдущего релиза, для их чтения откат не требуется.

```bash
python3 "$s/verify_highland_search.py" "$OUT/after" --capture
python3 "$s/verify_highland_search.py" "$OUT/after" --before "$REPORT/before" --native "$OUT/engine" --database "$FOREVER_DATABASE" --reference "$OUT/ref" --live
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --highland
```

Для сверки [оставшихся эффектов](effects.json) используется отдельная сборка с экспортом реестра обработчиков. Группы описывают прямые записи заклинаний без рекурсивного разбора срабатываний. Отсутствие поля типа эффекта в исходнике отражено как null.

```bash
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/registry" --item-registry
python3 scripts/test_gear_effect_backlog.py
python3 scripts/gear_effect_backlog.py --database "$FOREVER_DATABASE" --wowsims "$WOWSIMS_SRC" --bundle "$OUT/registry" --remaining "$REPORT/remaining.csv" | cmp - "$REPORT/effects.json"
```
