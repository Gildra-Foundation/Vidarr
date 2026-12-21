# Воспроизведение проверки Hand of Justice

Используются закреплённые версии ForeverSims и WoWSims Forever из `scripts/forever-auction/coverage.json`. Для предыдущего движка нужен Git-объект выпуска 50b18ebb1. Для исходных данных нужен каталог Forever с SHA-256 `1981c5fcee1e10265ba90436df9411c251892d39212f5aff98e3de3b44985234`. Команды выполняются в Bash из корня репозитория. Переменные `FOREVERSIMS_SRC` и `WOWSIMS_SRC` содержат пути к Git-репозиториям, `FOREVER_DATABASE` указывает на db.json, `OUT` на новую директорию, `REPORT` на распакованный архив. Требуются Rust, Cargo, Go, buf, protoc-gen-go и Python 3.11 или новее.

## Изолированные сборки и проверка исходных правил

```bash
set -euo pipefail
s=scripts/forever-auction
mkdir -p "$OUT"/{previous,results,trinket}
git archive 50b18ebb1 "$s" | tar -xf - -C "$OUT/previous"
sh "$OUT/previous/$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/old"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
for k in justice health ranged; do
  sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/$k" "--$k-control"
done
sh "$s/reference/test-justice.sh" "$WOWSIMS_SRC"
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/ref"
```

Исходные правила WoWSims находятся в `sim/common/forever/items_trinkets.go` и `items_weapons.go`, функция `registerExtraAttackVersus`. У заклинания 15600 шанс 3%, множитель 3 для семейства 16 и пауза 2000 мс. Дополнительная атака имеет номер 15601. В обычном контрольном бою шанс равен 1%. Сценарий с дворфом проверяется в исходных тестах WoWSims. Независимая оценка ForeverSims ограничена стандартной целью без указанного семейства.

## Сверка симуляторов

```bash
common=(--database "$FOREVER_DATABASE" --bundle "$OUT/engine")
python3 "$s/verify_justice.py" "${common[@]}" --old "$OUT/old" --probe "$OUT/justice" --report "$OUT/results"
python3 "$s/verify_justice_limits.py" regen "${common[@]}" --probe "$OUT/health" --report "$OUT/regen.json"
python3 "$s/verify_justice_limits.py" passive-ranged "${common[@]}" --probe "$OUT/ranged" --report "$OUT/passive-ranged.json"
python3 "$s/export_justice.py" "${common[@]}" --old "$OUT/old" --report "$OUT/results" --summary "$OUT/summary.json" --limits "$OUT" | cmp - "$s/native-justice.json"
python3 "$s/verify_justice_swaps.py" "${common[@]}" --probe "$OUT/justice" --report "$OUT/trinket/swaps.json" --table "$OUT/trinket/native-justice-swaps.json"
cmp "$OUT/trinket/native-justice-swaps.json" "$s/native-justice-swaps.json"
python3 "$s/verify_justice_loot.py" reference "$OUT/trinket" --database "$FOREVER_DATABASE" --reference "$OUT/ref"
for path in "$OUT"/results/*.json; do cmp "$path" "$REPORT/results/$(basename "$path")"; done
for f in summary regen passive-ranged trinket/swaps trinket/reference; do cmp "$OUT/$f.json" "$REPORT/$f.json"; done
FOREVER_DATABASE="$FOREVER_DATABASE" bash scripts/check-gear-editions.sh
python3 scripts/verify_justice_placements.py "${common[@]}" --results "$OUT/results" warrior-fury | cmp - "$REPORT/placements-a.jsonl"
python3 scripts/verify_justice_placements.py "${common[@]}" --results "$OUT/results" rogue-combat paladin-retribution | cmp - "$REPORT/placements-b.jsonl"
python3 scripts/verify_justice_precision.py "$OUT/engine" | cmp - "$REPORT/trinket/precision.json"
python3 scripts/gear_justice_audit.py "$REPORT"
python3 scripts/verify_justice_mutations.py "$REPORT" | cmp - "$REPORT/mutations.txt"
```

Результаты каждого боя сопоставляются с диагностической сборкой. Каждый набор использует 750 боёв по 120 секунд и одинаковый начальный параметр 3241701. Частоты сравниваются с 1% в каждом наборе по отдельности. Повторные применения тех же последовательностей случайных чисел не считаются независимыми наблюдениями. Сравнение версий не устанавливает точность ротаций в игре.

## Повторные запросы на DEV

Команды ниже создают гостевые задания на dev.wowarcana.com. Для точного сравнения нужен выпуск сервиса из smoke-final.json. В архиве сохранены ответы предыдущего выпуска без пользовательских идентификаторов.

```bash
rev=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["foreverWorker"])' "$REPORT/smoke-final.json")
cp -r "$REPORT/trinket/before" "$OUT/trinket/"
python3 "$s/verify_justice_search.py" "$OUT/after" --capture
python3 "$s/verify_justice_search.py" "$OUT/after" "${common[@]}" --before "$REPORT/before" --revision "$rev"
python3 "$s/verify_justice_loot.py" capture "$OUT/trinket/after"
python3 "$s/verify_justice_loot.py" verify "$OUT/trinket" "${common[@]}" --revision "$rev"
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --justice
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --utility-extra
```
