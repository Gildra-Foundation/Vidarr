# Forever · восстановление ресурсов и поиск в трёх подземельях

Для Energetic Rod (18321), Debt Collector (273827) и Skum’s Bucket (273137) разрешены шесть сравнений в ForeverSims. Профили разбойника и воина не используют ману, противник не наносит ударов. Предмет в каждой руке проверяется на точном комплекте, с привязкой к каталогу, сценарию и результату всех 750 боёв. Восстановление ресурсов не включено в DPS. Подбор для другого профиля, изменённого боя и неподтверждённой руки не получает вторую оценку.

В трёх подземельях проверяются 10 полных списков. Прямой расчёт оценивает 58 законных замен и 10 пустых исходных слотов. Ещё 14 вариантов исключены из-за ограничений экипировки. Для сравнения в ForeverSims используется собственный комплект с занятыми слотами. Сравнение пустой основной руки во втором симуляторе остаётся запрещённым.

Для [EV-0239](https://github.com/wowsims/forever/blob/9d41fb062cec6ed1998a20ab24d83f02e7c7772e/docs/evidence/EV-0239-energetic-rod-proc-rate-on-cast-time.md) отдельная экспериментальная сборка даёт 8 086 срабатываний по 48 маны, совпадая с декабрьской сборкой по числу событий во всех шести профилях. Фактический возврат после ограничения запасом маны у шамана различается. В эксперименте с одной целью поправка не меняет победителя. Для нескольких целей и активных механик восстановления в ForeverSims выводов нет.

## Повтор

Для обычной сборки WoWSims используются [правки частоты](gear-pair-dev.md), для ForeverSims — [сборка с реликвиями](gear-relic-dev.md). В REF лежат score-pair и score-pair-effect под именами score и score-effect. NATIVE_PROBE содержит диагностическую сборку с флагом --melee-control. В CURRENT и DECEMBER нужны соответствующие ревизии WoWSims. Все каталоги результатов должны быть новыми.

```sh
set -eu
s=scripts/forever-auction
mkdir -p "$OUT/isolated"
sh "$s/reference/build.sh" "$CURRENT" "$OUT/patched" --pair-rod-control
sh "$s/reference/build-comparison.sh" "$DECEMBER" "$OUT/upstream" --rod-control
cp "$OUT/patched/score-rod-full" "$OUT/isolated/score"
cp "$OUT/patched/score-rod" "$OUT/patched/WOWSIMS-REVISION" "$OUT/isolated/"
for mode in release upstream isolated; do
  bundle="$OUT/$mode"
  if [ "$mode" = release ]; then bundle="$OUT/patched"; fi
  python3 "$s/verify_rod_effect.py" --database "$DB" --bundle "$bundle" --mode "$mode" --report "$OUT/$mode.json"
done
python3 "$s/verify_rod_pool.py" "$OUT/complete" --database "$DB" --bundle "$REF"
python3 "$s/verify_rod_pool.py" "$OUT/isolated-pool" --database "$DB" --bundle "$OUT/isolated"
for spec in rogue-combat warrior-fury; do
  python3 "$s/verify_resource_hands.py" --database "$DB" --bundle "$NATIVE" --probe "$NATIVE_PROBE" --reference "$REF" --folder "$OUT" --spec "$spec"
done
python3 "$s/verify_resource_replay.py" --database "$DB" --bundle "$NATIVE" --report "$OUT/replay.json"
python3 "$s/verify_rod_pool.py" "$OUT/after" --revision "$REVISION"
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --rod-pool
python3 "$s/verify_dev_gear.py" "$OUT/cross"
```

Архив содержит оба прохода DEV, контрольные суммы результатов, сводку регрессий, четыре снимка и проверку доступности. Проверка архива выполняется через scripts/gear_checkpoint.py. Открытый пункт raidDrops сохраняет ненулевой код завершения.
