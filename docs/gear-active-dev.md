# Предметы с активными защитными эффектами · DEV

Используются те же сборки, что для [сравнения потерь здоровья](gear-survival-dev.md). В обоих симуляторах предмет без постоянных характеристик должен давать ровно тот же ряд DPS, что и пустой слот. Обычная проверка остальных предметов по-прежнему требует непустой набор характеристик. Отдельно проверяется, что симулятор действительно надел предмет.

```sh
cd scripts/forever-auction
python3 verify_active_defenses.py --database "$DB" --bundle "$ENGINE" --probe "$SLOT" \
  --reference "$CLONES" --health-reference "$REF_HEALTH" --health-native "$HEALTH" --folder "$OUT"
cmp "$OUT/table.json" native-active-defenses.json
python3 verify_smolderweb.py --database "$DB" --bundle "$ENGINE" --probe "$SLOT" \
  --reference "$CLONES" --folder "$OUT/eye"
cmp "$OUT/eye/table.json" native-smolderweb.json
python3 verify_active_controls.py --database "$DB" --bundle "$ENGINE" --report "$OUT/replay.json"
python3 verify_active_controls.py --eye --database "$DB" --bundle "$ENGINE" --report "$OUT/eye/replay.json"
python3 verify_active_search.py "$OUT/rank" --database "$DB" --bundle "$PRIMARY"
python3 verify_active_search.py "$OUT/after" --revision "$REV"
node ../../apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --smolderweb
```

Два кольцевых слота и два слота аксессуаров проверяются отдельно. 13143, 13164 и 280074 доступны только в контрольном примере разбойника без потери здоровья. У 13213 проверены разбойник и воин без снимаемого отрицательного эффекта. Условные эффекты не переносятся на другие специализации или условия боя.
