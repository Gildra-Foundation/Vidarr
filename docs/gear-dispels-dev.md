# Эффекты снятия ограничений и ответного урона

Сервис 91ed45dc9. Сверено 48 сочетаний для Heart of Noxxion, Slither Cord, Bandsaw Wristbands и Spiked Shell Band. Приняты только точные исходные профили второго движка при неподвижной цели без входящих атак. Исходные эффекты и характеристики закреплены по хешам. Для наручей на шамане затрагивается непроверенный комплект, поэтому сочетание исключено.

Ветви снятия яда и обездвиживания проверены при отсутствии обоих состояний. Дополнительная диагностика выполнялась с реальными событиями атак симулятора, в том числе с зарегистрированными блоками. Способности ответного урона 1292039, 1292670 и 1291698 не дали прибавки в этих тестах. При входящих ударах второе число по этим данным не выдаётся. Для Sporid Cape также требуется сверка дополнительного эффекта. Предмет в покрытие не включён.

## Повтор

Для REF использовать сборку --pair-control из [описания поправки](gear-pair-dev.md). В REFERENCE поместить score-pair под именем score, score-pair-effect под именем score-effect и исходный WOWSIMS-REVISION. Для ENGINE использовать [сборку с реликвиями](gear-relic-dev.md), для PROBE — --melee-control, для OUT — пустую папку. Для повтора после обновления взять исходные ответы DEV из папки before архива.

```sh
set -eu
s=scripts/forever-auction
mkdir -p "$OUT/profiles"
for spec in mage-fire druid-balance hunter-marksmanship priest-shadow shaman-elemental warlock-destruction rogue-combat warrior-fury paladin-retribution
do
  python3 "$s/verify_dispels.py" --spec "$spec" --database "$DB" --reference "$REFERENCE" --bundle "$ENGINE" --probe "$PROBE" --report "$OUT/profiles/$spec.json"
done
python3 "$s/export_dispels.py" "$OUT/table.json" "$OUT"/profiles/*.json
cmp "$OUT/table.json" "$s/native-dispels.json"
python3 "$s/verify_spikes.py" --database "$DB" --probe "$REF/score-pair-defense" --output "$OUT/blocks.jsonl"
python3 "$s/verify_dispel_search.py" "$OUT" --database "$DB" --bundle "$REFERENCE"
python3 "$s/verify_dispel_replay.py" --database "$DB" --bundle "$ENGINE" --folder "$OUT"
python3 "$s/verify_dispel_search.py" "$OUT/after" --revision "$WORKER"
python3 "$s/verify_dispel_replay.py" --database "$DB" --bundle "$ENGINE" --folder "$OUT" --revision "$WORKER"
cmp "$OUT/preview.json" "$OUT/replay.json"
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --slither-cord
```
