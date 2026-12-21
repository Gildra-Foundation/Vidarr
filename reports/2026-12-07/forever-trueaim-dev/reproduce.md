# Воспроизведение

Из корня репозитория запустить команды с Python 3.11 или новее. REPORT указывает на распакованный архив.

```bash
set -eu
python3 scripts/gear_trueaim_audit.py "$REPORT"
python3 scripts/verify_trueaim_mutations.py "$REPORT"
(cd "$REPORT" && sha256sum -c SHA256SUMS)
```

Для повторных измерений нужны база каталога DB и исходники симуляторов с ревизиями из table.json, новый каталог OUT, Go, Rust и инструменты Protocol Buffers. Использовать версию кода 0ec7fc705.

```bash
s=scripts/forever-auction
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/stats" --stat-control
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/ref" --skill-control
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/probe" --melee-control
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/ranged" --ranged-control
python3 "$s/verify_trueaim.py" --database "$DB" --bundle "$OUT/ref" --stats "$OUT/stats" --report "$OUT/primary.json"
python3 "$s/verify_trueaim_native.py" --database "$DB" --bundle "$OUT/engine" --melee "$OUT/probe" --ranged "$OUT/ranged" --primary "$OUT/primary.json" --report "$OUT/table.json"
python3 "$s/verify_trueaim_search.py" "$OUT" --database "$DB" --bundle "$OUT/stats"
cp -R "$REPORT/before" "$REPORT/after" "$OUT"
python3 "$s/verify_trueaim_replay.py" --database "$DB" --bundle "$OUT/engine" --folder "$OUT" --revision 0ec7fc705c921525e20425efa4efbcdb50553e6f
for name in primary table complete replay; do cmp "$REPORT/$name.json" "$OUT/$name.json"; done
```

Новые поиски на действующем dev используют гостевые сессии, для снимков нужны Playwright и Chromium.

```bash
python3 "$s/verify_trueaim_search.py" "$OUT/live"
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --trueaim
```
