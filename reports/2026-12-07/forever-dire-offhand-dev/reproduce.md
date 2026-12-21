# Воспроизведение

Из корня репозитория запустить команды с Python 3.11 или новее. REPORT указывает на распакованный архив.

```bash
set -eu
python3 scripts/gear_dire_offhand_audit.py "$REPORT"
python3 scripts/verify_dire_offhand_mutations.py "$REPORT"
(cd "$REPORT" && sha256sum -c SHA256SUMS)
```

Для повторных измерений нужны база каталога DB и исходники симуляторов с ревизиями из table.json, новый каталог OUT, Go, Rust и инструменты Protocol Buffers. Использовать версию кода 240e60ce2.

```bash
s=scripts/forever-auction
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/stats" --stat-control
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/ref" --skill-control
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/probe" --melee-control
python3 "$s/verify_dagger_primary.py" --database "$DB" --bundle "$OUT/ref" --stats "$OUT/stats" --report "$OUT/primary.json"
python3 "$s/verify_dire_offhand.py" --database "$DB" --bundle "$OUT/engine" --diagnostic "$OUT/probe" --primary "$OUT/primary.json" --report "$OUT/table.json"
python3 "$s/verify_dagger_search.py" "$OUT" --database "$DB" --bundle "$OUT/stats"
cp -R "$REPORT/before" "$REPORT/after" "$OUT"
python3 "$s/verify_dagger_replay.py" --database "$DB" --bundle "$OUT/engine" --folder "$OUT" --revision 240e60ce26c5a9ff8cf8cfc692a8bc2d658e26c9
for name in primary table complete replay; do cmp "$REPORT/$name.json" "$OUT/$name.json"; done
```

Новые поиски на действующем dev используют гостевые сессии, для снимков нужны Playwright и Chromium.

```bash
python3 "$s/verify_dagger_search.py" "$OUT/live"
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --dire-offhand
```
