# Пакетная проверка 53 оставшихся предметов Forever

Исходный список находится в forever-defense-pools-dev/remaining.csv. Для всех предметов сохраняются профиль, слот, источники, идентификаторы эффектов и хеши последовательностей урона. Числа из двух разных профилей напрямую не сравниваются. При одинаковом уроне с копией без эффекта допуск требует отдельного обоснования.

```sh
cd scripts/forever-auction
sh reference/build.sh "$WOWSIMS_SRC" "$PAIR" --pair-batch-control
sh reference/build.sh "$WOWSIMS_SRC" "$ATTACK" --attack-control
sh build-engine.sh "$FOREVER_SRC" "$ENGINE" --force-dev
sh build-engine.sh "$FOREVER_SRC" "$PROBE" --force-control
sh build-engine.sh "$FOREVER_SRC" "$CAST" --caster-dev
sh build-engine.sh "$FOREVER_SRC" "$METER" --caster-control
mkdir -p "$OUT" "$REF"
cp "$PAIR/score-pair" "$REF/score"
cp "$PAIR/score-pair-effect" "$REF/score-effect"
cp "$PAIR/WOWSIMS-REVISION" "$REF/"
cp "$REMAINING" "$OUT/remaining.csv"
ids=$(awk -F';' 'NR>1 {print $1}' "$REMAINING")
python3 verify_effect_batch.py --database "$DB" --bundle "$ENGINE" --reference "$REF" --probe "$ATTACK" --output "$OUT/ref" $ids
python3 verify_effect_components.py --database "$DB" --bundle "$ENGINE" --reference "$OUT/ref" --probe "$PROBE" --output "$OUT/native"
python3 verify_batch_events.py --database "$DB" --bundle "$ENGINE" --reference "$PAIR" --folder "$OUT"
python3 verify_cast_items.py --database "$DB" --bundle "$CAST" --probe "$METER" --folder "$OUT"
python3 verify_timed_items.py --database "$DB" --bundle "$CAST" --probe "$METER" --folder "$OUT"
python3 verify_batch_search.py "$OUT/rank" --database "$DB" --bundle "$REF"
python3 export_quiet.py --folder "$OUT" --database "$DB"
cmp native-quiet.json "$OUT/native-quiet.json"
python3 verify_quiet_swaps.py --database "$DB" --bundle "$CAST" --folder "$OUT/preview"
python3 verify_cast_swaps.py --database "$DB" --bundle "$CAST" --folder "$OUT/swaps"
PYTHONPATH=.. python3 -c 'from gear_effect_batch_audit import audit; import sys; print(len(audit(sys.argv[1])))' "$OUT"
```

Контрольный набор намеренно использует охотника для 12243 и 273819. ForeverSims отклонил их у друида. В каталоге rejected архива оставлены первичные измерения до смены профиля. При повторе обе стороны сразу используют охотника.

На неподвижной цели типа Dragonkin у посоха 11750 и клинка 17780 вероятность равна числу срабатываний в минуту, умноженному на длительность успешного заклинания в секундах с нижней границей 1,5 и делённому на 60. Ограничения повторных срабатываний составляют 10 и 100 мс. Для 22268 проверены вероятность 8%, прибавка 70 к силе заклинаний и время 10 секунд. Данные взяты из закреплённой версии WoWSims, файлов items_weapons.go, items_trinkets.go, sim/core/procs.go и таблицы spells_auto_gen.go. Изменённый бой, другой профиль и другая версия адаптера отклоняются.

Для 13937 проверяется одно применение на весь бой с прибавкой 20 интеллекта. Для 280071 действует 33 ловкости на 30 секунд. Для 280032 используется допущение WoWSims о распределении электрического разряда. Вероятность срабатывания составляет 15%, из них 75% направлены в противника. Серия ударов предмета не вызывает себя повторно. Для 274609 применение занимает 1,5 секунды. После попадания проверяются пять периодических ударов, после промаха их должно быть ноль. Сценарий ограничен закреплённой целью Dragonkin, базовыми профилями и 120 секундами. Данные не подтверждают другие цели, длительности или точность относительно журналов игры.

## События и полные поиски

Команды выполняются из scripts/forever-auction. Для двух этапов opportunities нужна сборка --pair-batch-control с отдельным исполняемым файлом score-opportunities и диагностическая сборка --caster-control. Обычная сборка не выводит действия персонажа.

```sh
for stage in primary native; do
  python3 verify_opportunities.py --database "$DB" --bundle "$CAST" --probe "$METER" --reference "$PAIR" --folder "$OUT" --output "$OUT/events" "$stage"
done
python3 verify_batch_search.py "$OUT/after" --revision "$REVISION"
python3 verify_violet_search.py "$OUT/after" --revision "$REVISION"
node ../../apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --batch-effects
```

У 9419, 10844, 18082, 18396 и 273003 флаг 0x10000 соответствует PROC_FLAG_DEAL_HARMFUL_SPELL в sim/core/dbcenums/proc_flags.go. Декодирование в sim/core/proc_types.go для этого флага требует CallbackOnCastComplete и ProcMaskSpellDamage. Измерены как положительные контроли у заклинателей, так и отсутствие этих событий у воина и охотника. Во втором симуляторе сохранён точный набор действий и число атак. Эффекты на профиле заклинателя всё ещё не подтверждены. Для 273041 флаг 0x222a8 охватывает входящие атаки и заклинания. Сверка разрешена только для измеренного разбойника без входящих попаданий с пустым слотом пояса.

В выпуске 97e4b5a69 девять предметов остаются без независимой оценки. Для 13353 у воина скелет присутствует в метриках с нулевым уроном. Контроль у чернокнижника с 18354 подтверждает учёт ненулевого урона питомца. Веб-подбор предупреждает об ограничении при замене с любой стороны, включая сохранённые результаты. Счётчики боя не заменяют журналы игры.

В пустой основной руке ForeverSims может создать фиктивный базовый урон. Поэтому проверка пустой руки на DEV ожидает отказ дополнительной оценки. Обычная замена проверена отдельно с Chanting Blade (14151). Для разбора расхождений ещё один тест повторяет исходный расчёт WoWSims с начальным предметом из ForeverSims. Остальные части экипировки и ротации по-прежнему различаются.

```sh
python3 verify_batch_search.py "$OUT/occupied-rank" --database "$DB" --bundle "$REF" --occupied
python3 verify_batch_search.py "$OUT/occupied" --revision "$REVISION" --occupied
python3 verify_batch_baselines.py --database "$DB" --bundle "$CAST" --reference "$REF" --folder "$OUT"
```
