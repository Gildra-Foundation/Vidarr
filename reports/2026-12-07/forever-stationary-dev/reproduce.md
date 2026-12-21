# Воспроизведение

В корне проекта задайте REPORT, OUT, DB, WOWSIMS_SRC, FOREVERSIMS_SRC. REPORT указывает на распакованный архив, OUT на новый каталог. Ревизии исходников и контрольная сумма базы записаны в table.json.

```bash
set -eu
s=scripts/forever-auction
(cd "$REPORT" && sha256sum -c SHA256SUMS)
python3 scripts/gear_stationary_audit.py "$REPORT"
python3 scripts/verify_stationary_mutations.py "$REPORT"
mkdir -p "$OUT"
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/ref" --effect-control
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/probe" --melee-control
set -- --database "$DB" --bundle "$OUT/engine"
python3 "$s/verify_stationary.py" "$@" --reference "$OUT/ref" --probe "$OUT/probe" --report "$OUT/a.json" --specs druid-balance mage-fire rogue-combat shaman-elemental warrior-fury
python3 "$s/verify_stationary.py" "$@" --reference "$OUT/ref" --probe "$OUT/probe" --report "$OUT/b.json" --specs hunter-marksmanship paladin-retribution priest-shadow warlock-destruction
python3 "$s/export_stationary.py" "$OUT/table.json" "$OUT/a.json" "$OUT/b.json"
python3 "$s/verify_stationary_search.py" "$OUT" --database "$DB" --bundle "$OUT/ref"
cp -r "$REPORT/before" "$REPORT/after" "$OUT/"
python3 "$s/verify_stationary_replay.py" "$@" --folder "$OUT"
python3 "$s/verify_stationary_replay.py" "$@" --folder "$OUT" --revision eebca937d778bcfd9cf55eed2c35d3bfd7e6b173
python3 "$s/verify_stationary_baseline.py" "$@" --folder "$OUT"
python3 "$s/verify_smelting_stats.py" --bundle "$OUT/ref" --folder "$OUT"
for name in table complete replay preview baseline primary-stats; do cmp "$REPORT/$name.json" "$OUT/$name.json"; done
```

Команды dev для соответствующего выпуска

```bash
python3 scripts/forever-auction/verify_stationary_search.py "$OUT/live"
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --stationary
```
