# Heart of Wyrmthalak · DEV

Поддержан второй слот аксессуара в контрольном примере разбойника с одной тренировочной целью. Изменённый бой, орки и неподтверждённые слоты отклоняются. Реальный поиск по набору персонажа использует WoWSims. Дополнительная оценка относится к другому комплекту и ротации ForeverSims.

Основной источник параметров в закреплённой версии WoWSims — регистрация 22321 в `sim/common/forever/stat_bonus_procs_auto_gen.go`, заклинания 27656 и 27655 в `sim/core/spelldata/spells_auto_gen.go`, бросок урона в `sim/core/spell_result.go`. Частота 1,95 в минуту является параметром модели WoWSims. Фактическое число срабатываний зависит от числа успешных атак и скорости каждой руки. Поле в игровых файлах не даёт независимого подтверждения этой частоты.

## Проверка

```sh
cd scripts/forever-auction
sh build-engine.sh "$FOREVER_SRC" "$ENGINE" --lash-dev
sh build-engine.sh "$FOREVER_SRC" "$PROBE" --lash-control
sh reference/build.sh "$WOWSIMS_SRC" "$REF_PROBE" --pair-control
cmp "$REF_PROBE/score-pair" "$PRIMARY/score"
python3 verify_flame_lash.py --database "$DB" --bundle "$ENGINE" --probe "$PROBE" \
  --reference "$PRIMARY" --ref-probe "$REF_PROBE" --folder "$OUT"
python3 -m unittest test_lash
node ../../apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --flame-lash
```

В каждом бою служебная строка Lash test хранит число попыток, сумму вероятностей и сумму p(1−p) в полях casts, damage и threat. В hits и crits записываются сумма и сумма квадратов бросков до модификаторов. В боевой строке Item - Flame Lash учитываются применения, промахи, попадания, критические удары и нанесённый урон. Аналитическая строка есть только у диагностической сборки. Тест сравнивает каждый результат с обычной сборкой.

Число применений должно отклоняться от суммы вероятностей меньше чем на пять стандартных отклонений. Средний бросок должен отличаться от 140 менее чем на единицу, дисперсия от 28²/3 менее чем на 15. Для орка отдельно проверяется утроение урона в WoWSims при тех же результатах попаданий.
