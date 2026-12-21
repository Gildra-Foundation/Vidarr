# Два эффекта Forever на DEV

Веб fa554b165 и сервис fbd9347aa. В исходной сборке отсутствовали частоты двух срабатываний. Для Soul Breaker использовано 1,85 срабатывания в минуту, для Ebon Hilt of Marduk — 1,95. [Измерения WoWSims](https://github.com/wowsims/forever/blob/9d41fb062cec6ed1998a20ab24d83f02e7c7772e/docs/evidence/EV-0234-proc-rates-of-five-weapons-from-the-11-29-sweep.md) и версия таблицы закреплены в verify_december_effects.py. Исходная версия движка и каталог остались прежними.

Сборка по умолчанию сохраняет исходные программы. Для DEV рядом с ними выпускаются score-pair, set-delta-pair и диагностическая score-pair-effect. Для использования исправления нужны первые две программы под именами score и set-delta, исходный WOWSIMS-REVISION и файл PAIR-RATES с полным хешем ревизии измерений. Проверка сверяет обе программы по SHA-256. В сохранённой выдаче без метки по-прежнему выводится предупреждение. При сравнении разных версий учитывается версия эффекта.

## Повтор проверки

Использовать отдельные пустые каталоги OUT и PATCHED. DB — исходная база. DECEMBER — файл assets/database/db.json из ревизии 9d41fb062cec6ed1998a20ab24d83f02e7c7772e. Переменная WORKER содержит полную ревизию проверяемого сервиса DEV.

```sh
set -eu
s=scripts/forever-auction
mkdir -p "$OUT/rank" "$PATCHED"
sh "$s/reference/build.sh" "$WOWSIMS" "$OUT/ref" --pair-control
cp "$OUT/ref/score-pair" "$PATCHED/score"
cp "$OUT/ref/set-delta-pair" "$PATCHED/set-delta"
cp "$OUT/ref/WOWSIMS-REVISION" "$PATCHED/"
echo 9d41fb062cec6ed1998a20ab24d83f02e7c7772e > "$PATCHED/PAIR-RATES"
python3 "$s/verify_december_effects.py" --database "$DB" --candidate "$DECEMBER" --release "$OUT/ref" --comparison "$OUT/ref" --part isolated --report "$OUT/isolated.json"
for spec in rogue-combat warrior-fury paladin-retribution
do
  python3 "$s/verify_isolated_rankings.py" --database "$DB" --bundle "$OUT/ref" --folder "$OUT/rank" --spec "$spec"
done
python3 "$s/verify_pair_sets.py" --database "$DB" --stock "$OUT/ref" --patched "$PATCHED" --out "$OUT/sets.json"
python3 "$s/verify_pair_live.py" "$OUT" "$WORKER"
```

Сценарий apps/web/scripts/verify-gear-effects-dev.mjs принимает каталог снимков и флаг --pair. Первый прогон с --before записывает исходную выдачу, второй с EXPECTED_DEV_WORKER сверяет сохранённые результаты, предупреждения и дельты. Для повтора на обновлённом DEV использовать архивный ui/before.json. Сверка в scripts/gear_pair_audit.py дополнительно сравнивает каждый прирост и его стандартную ошибку с парным расчётом. Измерения относятся к основному симулятору и не расширяют охват ForeverSims.
