# Проверка аксессуаров, защиты и семейства цели в Forever

Все измерения относятся к сборкам dev от 9 декабря 2026 года. Обычная цель — 120 секунд без атак противника. Для каждого варианта запускается 750 боёв с начальным значением 3241701. В отдельной повторной проверке друида используются 16 новых диапазонов по 750 боёв. Примеры ForeverSims имеют свою экипировку и ротацию.

## Подготовка

Выполнять из корня репозитория в окружении сборки Forever. Переменные SIM и WOW указывают на локальные исходники ForeverSims и WoWSims с ревизиями из coverage.json. DB указывает на проверенную базу WoWSims. OUT — новый каталог для результатов. Для сборок нужны инструменты из build-engine.sh и reference/build.sh. Диагностические сборки предназначены для автономной проверки.

```bash
set -eu
s=scripts/forever-auction
mkdir -p "$OUT"/{wind,defense,swine}
sh "$s/build-engine.sh" "$SIM" "$OUT/native"
sh "$s/build-engine.sh" "$SIM" "$OUT/meter" --mana-control
sh "$s/build-engine.sh" "$SIM" "$OUT/probe" --melee-control
sh "$s/reference/build.sh" "$WOW" "$OUT/effects" --effect-control
sh "$s/reference/build.sh" "$WOW" "$OUT/mana" --mana-control
sh "$s/reference/build.sh" "$WOW" "$OUT/damage" --defense-control
sh "$s/reference/build.sh" "$WOW" "$OUT/stats" --stat-control
```

## Измерения

```bash
python3 "$s/verify_second_wind.py" --database "$DB" --reference "$OUT/mana" --control "$OUT/effects" --output "$OUT/wind/primary.json"
python3 "$s/verify_native_wind.py" --database "$DB" --bundle "$OUT/native" --meter "$OUT/meter" --output "$OUT/wind/native.json"
cmp "$OUT/wind/native.json" "$s/native-second-wind.json"
for mode in '' --separate; do
  python3 "$s/verify_defensive_gear.py" --database "$DB" --bundle "$OUT/native" --reference "$OUT/effects" --probe "$OUT/probe" --stats "$OUT/stats" --folder "$OUT/defense" $mode
done
python3 "$s/verify_defensive_events.py" --database "$DB" --reference "$OUT/damage" --output "$OUT/defense/events.json"
python3 "$s/verify_defensive_table.py" "$OUT/defense"
cmp "$OUT/defense/table.json" "$s/native-defensive.json"
python3 "$s/verify_defensive_table.py" "$OUT/defense" --bundle "$OUT/native" --database "$DB"
for mode in '' --vacant; do
  python3 "$s/verify_swine.py" --database "$DB" --bundle "$OUT/native" --reference "$OUT/effects" --probe "$OUT/probe" --folder "$OUT/swine" $mode
done
python3 "$s/verify_swine_druid.py" --database "$DB" --reference "$OUT/effects" --output "$OUT/swine/replication.json"
python3 "$s/verify_swine_table.py" "$OUT/swine"
cmp "$OUT/swine/table.json" "$s/native-swine.json"
python3 "$s/verify_swine_exclusions.py" --database "$DB" --bundle "$OUT/native" --output "$OUT/swine/negative.json"
```

## Поиск и интерфейс

Первые четыре команды перебирают кандидатов автономно. Остальные обращаются к dev и создают гостевые задания. Для сравнения двух версий сохранить результаты до и после выкладки в разные каталоги. Скрипт verify_stationary_replay.py ожидает конкретные исходные ревизии для каждого выпуска. На новой версии исторические ответы берутся из архива соответствующего отчёта.

```bash
python3 "$s/verify_wind_search.py" "$OUT/wind" --database "$DB" --bundle "$OUT/effects"
python3 "$s/verify_defensive_search.py" "$OUT/defense" --database "$DB" --bundle "$OUT/effects"
python3 "$s/verify_swine_search.py" --database "$DB" --bundle "$OUT/effects" --output "$OUT/swine/complete.json"
python3 "$s/verify_swine_target.py" "$OUT/swine/target-direct.json" --database "$DB" --reference "$OUT/effects"
python3 "$s/verify_wind_search.py" "$OUT/wind/after"
python3 "$s/verify_wind_exclusions.py" "$OUT/wind/excluded.json"
python3 "$s/verify_defensive_search.py" "$OUT/defense/after"
python3 "$s/verify_swine_dev.py" "$OUT/swine/after"
python3 "$s/verify_swine_target.py" "$OUT/swine/target-after.json"
for mode in wind defensive swine; do
  node apps/web/scripts/verify-gear-reactive-dev.mjs "$OUT/ui-$mode" "--$mode"
done
```

Полная серия проверяет выбор при пустой ячейке. При смене семейства цели сравниваются две идентичные экипировки охотника. Изменяется только creatureFamily. Для боёв со специальной целью нельзя переносить вторую оценку с обычной цели.
