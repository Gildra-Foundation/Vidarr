# Защитные предметы из четырёх подземелий · DEV

Sporid Cape проверяется на девяти профилях. Для Tortoise Armor, Gold-plated Buckler и щита Олафа доступна сверка на воине. Ульдаман требует профиль Орды и подтверждённый источник 6908. Для остальных профилей в этом наборе используются штатные примеры. Другие условия боя исключены из независимой оценки.

Воин без входящих атак получил нулевой входящий урон. В режимах с физическими и огненными атаками противника WoWSims не воспроизвёл ни отражение урона плащом, ни снижение урона нагрудником. Поэтому при назначении танка или изменении цели сравнение этих предметов в ForeverSims отклоняется. Полезность медленного падения и активной защиты исключена из DPS. У нагрудника отдельно удаляли 40 единиц обычной и дополнительной брони.

```sh
cd scripts/forever-auction
sh build-engine.sh "$FOREVER_SRC" "$ENGINE" --force-dev
sh build-engine.sh "$FOREVER_SRC" "$PROBE" --force-control
sh reference/build.sh "$WOWSIMS_SRC" "$PAIR" --pair-control
sh reference/build.sh "$WOWSIMS_SRC" "$STATS" --stat-control
mkdir -p "$REF" "$OUT"
cp "$PAIR/score-pair" "$REF/score"
cp "$PAIR/score-pair-effect" "$REF/score-effect"
cp "$PAIR/WOWSIMS-REVISION" "$REF/"
python3 verify_defensive_drops.py --database "$DB" --bundle "$ENGINE" --probe "$PROBE" \
  --reference "$REF" --stats "$STATS" --folder "$OUT"
python3 verify_hide_events.py --database "$DB" --reference "$PAIR" --output "$OUT/events.json"
for group in hide shield; do
  python3 "verify_${group}_swaps.py" --database "$DB" --bundle "$ENGINE" --report "$OUT/$group-replay.json"
done
for group in hide olaf; do
  python3 "verify_${group}_search.py" "$OUT/rank" --database "$DB" --bundle "$REF"
  python3 "verify_${group}_search.py" "$OUT/after" --revision "$REV"
done
node ../../apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --defensive-pools
```

Сохранённые ответы прежней версии и исходные проверки пустых слотов находятся в архиве. Сверку выполняет scripts/gear_hide_audit.py.
