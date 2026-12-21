# Воспроизведение проверки 157 предметов

Для проверки нужны база DB с контрольной суммой catalog из первой строки part0.jsonl, исходники двух движков на закреплённых ревизиях, Go, Rust, Protocol Buffers и Python 3.11+. REPORT указывает на распакованный архив, OUT — на новый пустой каталог.

```bash
set -eu
s=scripts/forever-auction
(cd "$REPORT" && sha256sum -c SHA256SUMS)
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/ref" --effect-control
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/probe" --melee-control
cp "$REPORT/remaining.csv" "$OUT"
for part in 0 1; do
  python3 "$s/verify_remaining_effects.py" --database "$DB" --bundle "$OUT/ref" --remaining "$OUT/remaining.csv" --report "$OUT/part$part.jsonl" --part "$part"
done
python3 "$s/recheck_remaining_effects.py" --database "$DB" --bundle "$OUT/ref" --folder "$OUT" --report "$OUT/recheck.jsonl"
python3 "$s/verify_remaining_native.py" --database "$DB" --bundle "$OUT/engine" --diagnostic "$OUT/probe" --remaining "$OUT/remaining.csv" --report "$OUT/native.jsonl"
python3 "$s/audit_remaining_effects.py" --database "$DB" --bundle "$OUT/engine" --folder "$OUT"
for name in effects.csv summary.json; do cmp "$REPORT/$name" "$OUT/$name"; done
(cd "$s" && python3 -m unittest discover -s . -q)
```

Первая строка файлов part0.jsonl, part1.jsonl и native.jsonl содержит версии и состав выборки. В recheck.jsonl каждая строка представляет одно повторное сравнение. Для воспроизведения первичных измерений достаточно того же списка ID и эффектов. В начальном прогоне использован предыдущий CSV до удаления строки Trueaim без идентификаторов эффектов. В архиве сохранён актуальный список после удаления этой строки.
