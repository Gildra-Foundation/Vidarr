# Forever · неподвижная цель и аксессуары

Сервис dc7e8312f, веб bab8902ea. В девяти стандартных профилях проведены парные бои с Vigilance Charm (18370) в каждом слоте. Противник не атакует, поэтому вывод ограничен DPS и не относится к эффективности уклонения. Для Burst of Knowledge (11832) и Mindtap Talisman (18371) приняты только разбойник и воин. Оба класса не расходуют ману. Активация для других специализаций не подтверждена.

Результаты сравниваются по всем 750 боям с закреплёнными исходными данными и по дополнительному повтору с независимой подстановкой характеристик. Изменение цели, слота, предмета, комплекта или результата делает повтор недоступным. Измерены 26 сочетаний и отдельно шесть пустых исходных слотов. Пустые слоты не включаются в число уникальных сочетаний повторно.

Для русских подписей к подземельям и боссам используются [Чертоги танов](https://warcraft-forever.ru/npc/261319/) и [Руины Лордерона](https://warcraft-forever.ru/npc/250483/). Имена боссов сверяются одновременно по ID и исходному имени. При несовпадении сохраняется исходная подпись. Оригинальные английские имена всех 238 NPC проверяет test-farm-frequency.mjs.

## Повтор

Для обычной сборки REF см. [поправку WoWSims](gear-pair-dev.md). Обычная и диагностическая сборки NATIVE и PROBE описаны в [проверке топоров](gear-axe-dev.md). DB, REVISION и OUT обозначают закреплённый каталог, версию сервиса на DEV и новый каталог результатов.

```sh
set -eu
s=scripts/forever-auction
mkdir -p "$OUT/profiles"
for spec in druid-balance hunter-marksmanship mage-fire paladin-retribution priest-shadow rogue-combat shaman-elemental warlock-destruction warrior-fury; do
  python3 "$s/verify_dispels.py" --trinkets --database "$DB" --reference "$REF" --bundle "$NATIVE" --probe "$PROBE" --spec "$spec" --report "$OUT/profiles/$spec.json"
done
python3 "$s/export_dispels.py" --trinkets "$OUT/table.json" "$OUT"/profiles/*.json
cmp "$OUT/table.json" "$s/native-trinket-controls.json"
python3 "$s/verify_trinket_controls.py" --database "$DB" --bundle "$NATIVE" --report "$OUT/replay.json"
python3 "$s/verify_trinket_search.py" "$OUT/rank" --database "$DB" --bundle "$REF"
python3 "$s/verify_trinket_search.py" "$OUT/after" --revision "$REVISION"
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --vigilance
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --rogue-axes
```
