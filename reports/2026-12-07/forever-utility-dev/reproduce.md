# Повтор проверки предметов с пассивными эффектами

Команды выполняются из корня репозитория. REPORT указывает на распакованный архив. Для первых двух проверок нужны только Python и архив.

```bash
python3 scripts/gear_utility_audit.py "$REPORT"
python3 scripts/verify_utility_mutations.py "$REPORT" | cmp - "$REPORT/mutations.json"
```

Для полной сверки укажите пути к исходникам WoWSims Forever 3e8c0ec07c76c20a0ca36284ecfc42a236276aa2 и ForeverSims ea291ead6723893c4e491197b2b6eb0fcb7b35a7, каталог OUT для новой сборки и путь FOREVER_DATABASE к базе db.json. Нужны Go, buf, protoc-gen-go, Rust и зависимости из закреплённых версий. Диагностические сборки остаются вне DEV.

```bash
set -eu
s=scripts/forever-auction
mkdir -p "$OUT"
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/ref" --utility-control
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/registry" --item-registry
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/diag" --health-control
python3 scripts/gear_effect_backlog.py --database "$FOREVER_DATABASE" --wowsims "$WOWSIMS_SRC" --bundle "$OUT/registry" --remaining "$REPORT/previous-remaining.csv" | cmp - "$REPORT/effects.json"
args=(--database "$FOREVER_DATABASE" --bundle "$OUT/engine")
for group in a b; do
  if [ "$group" = a ]; then
    specs=(druid-balance mage-fire rogue-combat shaman-elemental warrior-fury)
  else
    specs=(hunter-marksmanship paladin-retribution priest-shadow warlock-destruction)
  fi
  python3 "$s/verify_utility.py" "${args[@]}" --reference "$OUT/ref" --control "$OUT/diag" --report "$OUT/$group.json" --specs "${specs[@]}"
  cmp "$OUT/$group.json" "$REPORT/$group.json"
done
python3 "$s/export_utility.py" --effects "$REPORT/effects.json" "$OUT/a.json" "$OUT/b.json" | cmp - "$s/native-utility.json"
python3 "$s/replay_utility.py" "${args[@]}" --scope --report "$OUT/scope.json"
python3 "$s/replay_utility.py" "${args[@]}" --report "$OUT/placements-a.json" --specs rogue-combat hunter-marksmanship mage-fire priest-shadow warlock-destruction
python3 "$s/replay_utility.py" "${args[@]}" --report "$OUT/placements-b.json" --specs warrior-fury paladin-retribution shaman-elemental druid-balance
for name in scope placements-a placements-b; do cmp "$OUT/$name.json" "$REPORT/$name.json"; done
search=(--before "$REPORT/before" --native "$OUT/engine" --database "$FOREVER_DATABASE" --reference "$OUT/ref")
python3 "$s/verify_utility_search.py" "$OUT/preview" "${search[@]}"
cmp "$OUT/preview/replay.json" "$REPORT/preview/replay.json"
GEAR_REPORT_DIR="$OUT/regression" bash scripts/check-gear-editions.sh
```

Далее создаются гостевые задания на DEV. Для сравнения с архивом нужна указанная там версия сервиса. Исходные ответы находятся в before, откат не требуется.

```bash
python3 "$s/verify_utility_search.py" "$OUT/after" --capture
python3 "$s/verify_utility_search.py" "$OUT/after" "${search[@]}" --live
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --utility
```
