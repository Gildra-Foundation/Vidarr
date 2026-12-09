# Защитные предметы Forever на DEV

Сравнение ограничено уроном в бою на 120 секунд без атак цели. Для Lucky Shovelnose Tuft проверяются характеристики, без оценки активного уклонения. Для Ring of Saviors и Behemoth Bones нужна дополнительная проверка здоровья. У обоих симуляторов на контрольных персонажах все 750 боёв должны пройти без зарегистрированного уменьшения здоровья. Урон и выживаемость других персонажей эти наблюдения не подтверждают.

## Воспроизведение

Для основного расчёта нужны проверенные сборки WoWSims с контролем копий предметов и с инструментированием здоровья. Для ForeverSims нужны основной движок, контроль слота и контроль здоровья. Все три сборки используют одинаковые исправления.

```sh
cd scripts/forever-auction
sh build-engine.sh "$FOREVER_SRC" "$ENGINE" --axe-dev
sh build-engine.sh "$FOREVER_SRC" "$SLOT" --axe-control
sh build-engine.sh "$FOREVER_SRC" "$HEALTH" --axe-health-control
python3 verify_survival.py --database "$DB" --bundle "$ENGINE" --probe "$SLOT" \
  --reference "$CLONES" --health-reference "$REF_HEALTH" --health-native "$HEALTH" --folder "$OUT"
cmp "$OUT/table.json" native-survival.json
python3 verify_survival_controls.py --database "$DB" --bundle "$ENGINE" --report "$OUT/replay.json"
python3 verify_survival_search.py "$OUT/rank" --database "$DB" --bundle "$PRIMARY"
python3 verify_survival_search.py "$OUT/after" --revision "$REV"
node ../../apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --behemoth
```

Контроль срабатывает на изменении набора характеристик, слота, профиля, условий боя или результата. Архив содержит зарегистрированные события уменьшения здоровья. Их число не равно количеству боёв с потерями. Измерение включает и расход собственного здоровья.
