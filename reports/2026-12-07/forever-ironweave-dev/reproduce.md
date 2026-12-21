# Воспроизведение

Для сверки распакованного архива запустить из корня проекта с Python 3.11 или новее. REPORT указывает на каталог с отчётом.

```bash
set -eu
python3 scripts/gear_ironweave_audit.py "$REPORT"
python3 scripts/verify_ironweave_mutations.py "$REPORT"
(cd "$REPORT" && sha256sum -c SHA256SUMS)
```

Повторные измерения требуют нового каталога OUT, базы DB с контрольной суммой из table.json и двух репозиториев симуляторов на указанных там ревизиях. Для сборки нужны Rust, Go и инструменты Protocol Buffers.

```bash
set -eu
s=scripts/forever-auction
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/stats" --stat-control
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/sets" --set-control
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/probe" --skill-control
python3 "$s/verify_ironweave_primary.py" --database "$DB" --bundle "$OUT/stats" --report "$OUT/primary.json"
python3 "$s/verify_ironweave_native.py" --database "$DB" --bundle "$OUT/engine" --diagnostic "$OUT/probe" --primary "$OUT/primary.json" --report "$OUT/table.json"
python3 "$s/verify_ironweave_slots.py" --database "$DB" --bundle "$OUT/engine" --report "$OUT/slots.json"
python3 "$s/verify_ironweave_sets.py" --database "$DB" --bundle "$OUT/sets" --report "$OUT/sets.json"
python3 "$s/verify_ironweave_ranking.py" --database "$DB" --bundle "$OUT/stats" --report "$OUT/complete.json"
cp -R "$REPORT/before" "$REPORT/after" "$OUT"
python3 "$s/verify_ironweave_replay.py" --database "$DB" --folder "$OUT" --revision 854530453240106e7df097669da7ef4bcb2775c1
for name in primary table slots sets complete replay;do cmp "$REPORT/$name.json" "$OUT/$name.json";done
```

Для нового прогона на действующем dev используются гостевые сессии. Для снимков нужны Playwright и Chromium.

```bash
python3 "$s/verify_ironweave_search.py" "$OUT/live"
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --ironweave
```
