# Кольцо и три аксессуара с эффектами контроля · DEV

Предметы 273820, 273643, 274152 и 274641 проверяются в обоих допустимых слотах для каждого из девяти контрольных профилей. Для неподвижной цели без входящих атак учитываются постоянные характеристики. Польза от защиты от страха, перемещения, оглушения и замедления остаётся за пределами расчёта DPS. В результате сохраняется список исключённых эффектов.

На каждое сочетание приходится 750 боёв по 120 секунд. WoWSims сравнивает оригинал с копией без обработчика. ForeverSims сверяет расположение предмета и повторяет расчёт с характеристиками, переданными отдельно. Для кольца без постоянных характеристик оба симулятора используют дополнительный контроль с пустым слотом.

```sh
cd scripts/forever-auction
sh build-engine.sh "$FOREVER_SRC" "$ENGINE" --force-dev
sh build-engine.sh "$FOREVER_SRC" "$PROBE" --force-control
sh reference/build.sh "$WOWSIMS_SRC" "$PAIR" --pair-control
mkdir -p "$REF" "$OUT"
cp "$PAIR/score-pair" "$REF/score"
cp "$PAIR/score-pair-effect" "$REF/score-effect"
cp "$PAIR/WOWSIMS-REVISION" "$REF/"
python3 verify_crowd_control.py --database "$DB" --bundle "$ENGINE" --probe "$PROBE" --reference "$REF" --folder "$OUT"
cmp "$OUT/table.json" native-crowd-control.json
python3 verify_control_swaps.py --database "$DB" --bundle "$ENGINE" --report "$OUT/replay.json"
python3 verify_control_search.py "$OUT/rank" --database "$DB" --bundle "$REF"
python3 verify_control_search.py "$OUT/after" --revision "$REV"
node ../../apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --crowd-control
```

Для сравнения релизов нужны исходные ответы DEV из каталога before в архиве. Проверка scripts/gear_crowd_audit.py сопоставляет полный перебор, ответы сервиса, повторные замеры, скриншоты и обе таблицы покрытия.
