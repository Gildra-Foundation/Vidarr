# Как повторить проверку

В корне репозитория с Python 3.11 или новее. REPORT указывает на распакованный архив.

```bash
set -eu
python3 scripts/gear_skill_audit.py "$REPORT"
python3 scripts/verify_skill_mutations.py "$REPORT"
(cd "$REPORT" && sha256sum -c SHA256SUMS)
```

Для нового прогона нужны исходники WoWSims и ForeverSims на ревизиях из table.json, база DB с соответствующей контрольной суммой, Rust, Go и инструменты сборки Protocol Buffers. OUT указывает на новый пустой каталог. Сравнение старой и новой выдачи использует сохранённые результаты гостевых запросов двух последовательных версий dev.

```bash
set -eu
s=scripts/forever-auction
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/reference" --skill-control
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/stats" --stat-control
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/probe" --skill-control
python3 "$s/verify_skill_effects.py" --bundle "$OUT/engine" --database "$DB" --reference "$OUT/reference" --report "$OUT/primary.json"
python3 "$s/verify_skill_native.py" --bundle "$OUT/engine" --diagnostic "$OUT/probe" --database "$DB" --primary "$OUT/primary.json" --folder "$OUT/full"
python3 "$s/export_skill_controls.py" --primary "$OUT/primary.json" --folder "$OUT/full" --output "$OUT/table.json"
python3 "$s/verify_skill_slots.py" --database "$DB" --bundle "$OUT/engine" --report "$OUT/slots.json"
python3 "$s/verify_separate_armor.py" --database "$DB" --bundle "$OUT/stats" --report "$OUT/armor.json"
python3 "$s/verify_skill_reference.py" --database "$DB" --reference "$OUT/reference" --report "$OUT/reference.json"
cp -R "$REPORT/before" "$REPORT/after" "$OUT"
python3 "$s/verify_skill_replay.py" --folder "$OUT" --database "$DB" --bundle "$OUT/engine" --revision 1baa0298ad91aa1d3be9b8e014c8be3cd978f1c4
for f in primary table slots armor reference replay;do cmp "$OUT/$f.json" "$REPORT/$f.json";done
```

Повторные запросы к работающему dev используют временные гостевые сессии. Для снимков нужны Playwright и Chromium. Хеш сборки в новом ответе зависит от текущего сервиса.

```bash
python3 "$s/verify_skill_search.py" "$FRESH/after"
python3 "$s/verify_skill_replacement.py" --bundle "$OUT/engine" --reference "$OUT/reference" --database "$DB" --report "$FRESH/occupied.json"
node apps/web/scripts/verify-gear-sets-dev.mjs "$FRESH/ui" --skill-items
```
