# Повтор проверки предметов для правой руки

Задайте REPORT для распакованного архива, OUT для новой сборки и DB для db.json. В WOWSIMS_SRC и FOREVERSIMS_SRC укажите репозитории на ревизиях из table.json. Вручную изменять данные предметов не нужно.

```bash
set -eu
s=scripts/forever-auction
(cd "$REPORT" && sha256sum -c SHA256SUMS)
python3 scripts/gear_mainhand_audit.py "$REPORT"
python3 scripts/verify_mainhand_mutations.py "$REPORT"
mkdir -p "$OUT"
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/ref" --effect-control
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/counters" --attack-control
cmp "$OUT/ref/score" "$OUT/counters/score"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/probe" --melee-control
set -- --database "$DB" --checkout "$WOWSIMS_SRC" --remaining "$REPORT/previous-remaining.csv"
for i in 0 1; do
  python3 "$s/verify_mainhand_events.py" "$@" --reference "$OUT/ref" --probe "$OUT/counters" --part "$i" --report "$OUT/main$i.jsonl"
  python3 "$s/verify_mainhand_native.py" "$@" --bundle "$OUT/engine" --probe "$OUT/probe" --part "$i" --report "$OUT/native$i.jsonl"
done
python3 "$s/export_mainhand_events.py" "$@" --folder "$OUT"
python3 "$s/verify_mainhand_search.py" "$OUT" --database "$DB" --bundle "$OUT/ref"
python3 "$s/verify_locked_events.py" --database "$DB" --reference "$OUT/ref" --probe "$OUT/counters" --folder "$OUT"
cp -r "$REPORT/before" "$REPORT/after" "$OUT/"
set -- --database "$DB" --bundle "$OUT/engine" --folder "$OUT"
python3 "$s/verify_mainhand_replay.py" "$@"
python3 "$s/verify_mainhand_replay.py" "$@" --revision 90ea91abc9b63c5cf35775e60b0664860fa19923
for name in table placements.csv complete paired locked-events replay preview; do
  if [ "$name" != placements.csv ]; then name="$name.json"; fi
  cmp "$REPORT/$name" "$OUT/$name"
done
```

Команды для соответствующей версии dev

```bash
python3 scripts/forever-auction/verify_mainhand_search.py "$OUT/live"
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --mainhand-events
```
