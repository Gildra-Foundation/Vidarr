# Повторение проверок

Исходный код сервиса DEV соответствует e255bfea7, предшествующий выпуск 6f0030e3e. Используются версии WoWSims и ForeverSims из scripts/forever-auction/coverage.json, каталог db.json с SHA-256 из table.json и стандартные демонстрационные профили. Из корня репозитория задать пути к двум Git-репозиториям, файлу каталога, распакованному архиву и новой пустой папке для результатов. Нужны Go, buf, protoc-gen-go, Rust, Cargo, Python 3.11+, Node.js и Chromium для Playwright.

```bash
set -eu
s=scripts/forever-auction
sh "$s/reference/test-silksand.sh" "$WOWSIMS_SRC"
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/reference"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/probe" --ranged-control
python3 "$s/verify_silksand.py" --database "$FOREVER_DATABASE" --bundle "$OUT/engine" --diagnostic "$OUT/probe" --report "$OUT/table.json"
cmp "$OUT/table.json" "$REPORT/table.json"
python3 "$s/verify_silksand_search.py" reference "$OUT" --database "$FOREVER_DATABASE" --reference "$OUT/reference"
cmp "$OUT/reference.json" "$REPORT/reference.json"
cp -R "$REPORT/before" "$OUT/before"
cp -R "$REPORT/after" "$OUT/after"
python3 "$s/verify_silksand_search.py" verify "$OUT" --database "$FOREVER_DATABASE" --bundle "$OUT/engine" --revision e255bfea7b0121d3943b1a35573c6733a78dc43e
cmp "$OUT/replay.json" "$REPORT/replay.json"
python3 scripts/gear_silksand_audit.py "$REPORT"
python3 scripts/verify_silksand_mutations.py "$REPORT"
```

Команды ниже запускают новые гостевые запросы исключительно на DEV. Они требуют совпадающей версии сервиса. Для снятия начального состояния используется тот же сценарий на предыдущем выпуске. Каждый запрос создаёт независимую сессию и проверяет отказ для второго гостя.

```bash
python3 "$s/verify_silksand_search.py" capture "$OUT/live"
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --silksand
```
