# Как воспроизвести сверку

Для проверки уже собранного архива распаковать его в REPORT и запустить из корня проекта с Python 3.11 или новее.

```bash
set -eu
python3 scripts/gear_loksey_audit.py "$REPORT"
python3 scripts/verify_loksey_mutations.py "$REPORT"
(cd "$REPORT" && sha256sum -c SHA256SUMS)
```

Новый расчёт требует Go, Rust, Protocol Buffers и исходников двух симуляторов, закреплённых скриптами сборки. Версии и контрольная сумма базы приведены в table.json. В OUT использовать пустой каталог. Снимки исходной выдачи получены на сервисе 604d3d659, повторной на ff5a7081b. Оба выпуска использовали веб-сборку 1649518e8.

```bash
set -eu
s=scripts/forever-auction
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/reference" --mob-control
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/diagnostic" --ranged-control
python3 "$s/verify_loksey_reference.py" --database "$DB" --reference "$OUT/reference" --report "$OUT/reference.json"
python3 "$s/verify_loksey_native.py" --database "$DB" --bundle "$OUT/engine" --diagnostic "$OUT/diagnostic" --report "$OUT/table.json"
python3 "$s/verify_loksey_targets.py" --database "$DB" --bundle "$OUT/engine" --report "$OUT/targets.json"
cp -R "$REPORT/before" "$REPORT/after" "$OUT"
python3 "$s/verify_loksey_replay.py" --folder "$OUT" --database "$DB" --bundle "$OUT/engine" --revision ff5a7081bccb5d22a786390defeb00357e97a907
for f in reference table targets replay; do cmp "$OUT/$f.json" "$REPORT/$f.json"; done
```

Повторные запросы к работающему DEV используют гостевые сессии и демонстрационных персонажей. Команды для текущей версии сервиса приведены ниже. Прямое сравнение с архивом требует учитывать фактически запущенную версию. Для браузерной части нужны Playwright и Chromium.

```bash
python3 scripts/forever-auction/verify_loksey_search.py "$FRESH/after"
node apps/web/scripts/verify-gear-sets-dev.mjs "$FRESH/ui" --loksey
```
