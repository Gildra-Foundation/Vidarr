# Force Imbued Gauntlets · DEV

Встроенная проверка 18383 ограничена пустым слотом рук воина. У исходного контрольного воина перчатки относятся к комплекту, для которого потеря бонуса не проверена. Оценка для паладина доступна в основном симуляторе.

По данным WoWSims Forever, заклинание 1302248 вызывает 1302247 на каждом успешном ударе ближнего боя. Учитываются промахи и критические попадания самого заклинания. Сверка отклоняет расхождение числа успешных атак и попыток нанесения дополнительного урона в любом из 750 боёв. В диагностическом режиме счётчик успешных атак ведётся отдельно от счётчика заклинания.

```sh
cd scripts/forever-auction
sh build-engine.sh "$FOREVER_SRC" "$ENGINE" --force-dev
sh build-engine.sh "$FOREVER_SRC" "$PROBE" --force-control
sh reference/build.sh "$WOWSIMS_SRC" "$REF_PROBE" --pair-control
sh reference/build.sh "$WOWSIMS_SRC" "$STATS" --stat-control
python3 verify_force.py "$OUT/checked" --database "$DB" --bundle "$ENGINE" --probe "$PROBE" \
  --reference "$PRIMARY" --ref-probe "$REF_PROBE" --stats "$STATS"
python3 verify_force.py "$OUT/rank" --database "$DB" --reference "$PRIMARY" --rank
python3 verify_force.py "$OUT/after" --revision "$REV"
node ../../apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --dire-gloves
```

Контрольный результат перчаток оценивается самостоятельно. В полных списках Забытого города для воина и паладина должны сохраниться более сильные варианты. Все численные проверки относятся к симуляции, игровыми журналами они не подтверждены.
