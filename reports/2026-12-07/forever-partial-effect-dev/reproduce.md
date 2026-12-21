# Воспроизведение

REPORT указывает на распакованный архив, OUT на новый каталог, DB на закреплённый каталог. Нужны исходники WoWSims и ForeverSims на ревизиях из primary.jsonl и native.jsonl. Запуск из корня проекта.

```bash
set -eu
s=scripts/forever-auction
(cd "$REPORT" && sha256sum -c SHA256SUMS)
python3 scripts/verify_partial_effect_mutations.py "$REPORT"
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/ref" --effect-control
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/probe" --melee-control
set -- --database "$DB" --screen "$REPORT/screen"
python3 "$s/verify_effect_disagreements.py" "$@" --bundle "$OUT/ref" --report "$OUT/primary.jsonl"
python3 "$s/verify_effect_disagreements.py" "$@" --bundle "$OUT/engine" --diagnostic "$OUT/probe" --report "$OUT/native.jsonl"
python3 "$s/verify_effect_seeds.py" "$@" --bundle "$OUT/engine" --reference "$OUT/ref" --diagnostic "$OUT/probe" --folder "$OUT"
python3 "$s/audit_effect_disagreements.py" "$@" --folder "$OUT"
python3 "$s/verify_partial_effect.py" --database "$DB" --bundle "$OUT/ref" --checkout "$WOWSIMS_SRC" --before "$REPORT/ui/before.json" --report "$OUT/replay.json"
for f in replay.json summary.json comparison.csv; do cmp "$REPORT/$f" "$OUT/$f"; done
```

Браузерный сценарий запускается на dev командой node apps/web/scripts/verify-gear-effects-dev.mjs КАТАЛОГ --partial. Для проверки обновления в каталоге нужен ui/before.json от предыдущей сборки. Параметр --before использовался на 1649518e8.
