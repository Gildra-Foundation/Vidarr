# Проверка Ульдамана и Пика Чёрной горы

Версия worker до изменения — e255bfea7, после — 604d3d659. Снимки получены отдельно на каждом выпуске. Для проверки готового архива нужны репозиторий и Python 3.11+. Выполнять из корня репозитория.

```bash
set -eu
python3 scripts/gear_dalrend_audit.py "$REPORT"
python3 scripts/verify_dalrend_mutations.py "$REPORT"
```

Для нового расчёта задать пути к копиям WoWSims и ForeverSims из coverage.json, базе каталога, распакованному архиву и пустому каталогу OUT. Нужны компиляторы и зависимости Go, Protocol Buffers, Rust и Python. Бинарный файл stats выдаёт итоговые характеристики из того же закреплённого исходного кода WoWSims.

```bash
s=scripts/forever-auction
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/reference" --stat-control
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/diagnostic" --ranged-control
python3 "$s/verify_dalrend_bonus.py" --database "$FOREVER_DATABASE" --reference "$OUT/reference" --stats "$OUT/reference" --report "$OUT/bonus.json"
python3 "$s/verify_dalrend_native.py" --database "$FOREVER_DATABASE" --bundle "$OUT/engine" --diagnostic "$OUT/diagnostic" --bonus "$OUT/bonus.json" --report "$OUT/table.json"
python3 "$s/verify_dalrend_search.py" reference "$OUT" --database "$FOREVER_DATABASE" --reference "$OUT/reference"
for f in bonus table reference; do cmp "$REPORT/$f.json" "$OUT/$f.json"; done
cp -R "$REPORT/before" "$REPORT/after" "$REPORT/locked-before" "$REPORT/locked-after" "$OUT"
rev=604d3d6595367fec8f2c4763d1a6faa69c569249
python3 "$s/verify_dalrend_search.py" verify "$OUT" --database "$FOREVER_DATABASE" --bundle "$OUT/engine" --revision "$rev"
cmp "$REPORT/replay.json" "$OUT/replay.json"
python3 "$s/verify_locked_hand.py" "$OUT" --verify "$rev"
```

Для нового гостевого поиска создать отдельный каталог FRESH. Команды используют только dev.wowarcana.com и проверяют изоляцию сессий. Снимки действительны для установленной на момент запуска версии. Сценарий браузера требует Playwright и Chromium.

```bash
python3 "$s/verify_locked_hand.py" "$FRESH/locked-after"
python3 "$s/verify_dalrend_search.py" capture "$FRESH/after"
node apps/web/scripts/verify-gear-sets-dev.mjs "$FRESH/ui" --dalrend
```
