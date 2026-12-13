# Проверка пяти реликвий Forever на DEV

Ревизия db03d65c0 использует основной расчёт [с двумя декабрьскими поправками](gear-pair-dev.md). Для пустого слота 16 в трёх профилях проверяется соответствие слоту relic второго движка. Занятый слот исключён, чтобы замена не оставила активную реликвию прежнего комплекта. При смене исходного каталога, сборки, продолжительности, начального числа генератора или условий боя контрольные суммы требуют новой проверки.

Для шамана основанием служат [регистрация Totem of Rage](https://github.com/wowsims/forever/blob/3e8c0ec07c76c20a0ca36284ecfc42a236276aa2/sim/shaman/item_totems.go) и [эффекты 704622 и 1328150 заклинания 27859](https://github.com/wowsims/forever/blob/3e8c0ec07c76c20a0ca36284ecfc42a236276aa2/sim/core/spelldata/spells_auto_gen.go). В отдельной сборке ForeverSims множитель 1,02 применяется к прямому и периодическому урону Shock только для строки Forever с явной меткой. Проверка сверяет весь урон каждого боя с прибавкой, вычисленной по урону этих заклинаний без бонуса. Данный профиль применяет Flame Shock. Отдельных наблюдений Earth Shock и Frost Shock нет.

Два идола меняют затраты ресурсов в обликах, не используемых в проверенном профиле Balance. У книг паладина проверен только DPS Воздаяния. Не переносить результаты на лечение, снятие эффектов и другие специализации.

## Воспроизведение

Для команд нужны чистый OUT и ревизии из инструкции по сборке ForeverSims. REF содержит score-pair и score-pair-effect. Для двух прогонов DEV используются ревизии сервисов до и после обновления. Папка before с исходным прогоном доступна в архиве отчёта.

```sh
set -eu
s=scripts/forever-auction
mkdir -p "$OUT"
sh "$s/build-engine.sh" "$FOREVERSIMS" "$OUT/probe" --relic-control
sh "$s/build-engine.sh" "$FOREVERSIMS" "$OUT/engine" --relic-dev
python3 "$s/verify_relic_effects.py" --database "$DB" --bundle "$REF" --report "$OUT/primary.json"
python3 "$s/verify_relic_native.py" --database "$DB" --bundle "$OUT/engine" --probe "$OUT/probe" --folder "$OUT"
python3 "$s/export_relics.py" "$OUT"
cmp "$OUT/table.json" "$s/native-relics.json"
python3 "$s/verify_relic_replay.py" --database "$DB" --bundle "$OUT/engine" --folder "$OUT"
python3 "$s/verify_relic_search.py" "$OUT/after" "$WORKER"
python3 "$s/verify_relic_replay.py" --database "$DB" --bundle "$OUT/engine" --folder "$OUT" --revision "$WORKER"
cmp "$OUT/preview.json" "$OUT/replay.json"
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --totem
```
