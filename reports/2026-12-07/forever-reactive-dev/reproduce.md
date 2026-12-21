# Повторение проверок

Команды выполняются из корня репозитория. OUT указывает на распакованный архив, TMP на пустой рабочий каталог. Понадобятся Python, Go, генератор protobuf, зависимости веб-приложения и Playwright. SRC указывает на Git-репозиторий WoWSims с ревизией из table.json, DB на соответствующую базу, NATIVE и PROBE на основной и диагностический комплекты ForeverSims с проверкой размещения. Двоичные файлы и исходные базы в архив не входят.

~~~bash
set -eu
s=scripts/forever-auction
mkdir -p "$TMP"
sh "$s/reference/build.sh" "$SRC" "$TMP/ref" --effect-control
sh "$s/reference/build.sh" "$SRC" "$TMP/events" --incoming-control
cmp "$TMP/ref/score" "$TMP/events/score"
args=(--database "$DB" --reference "$TMP/ref" --bundle "$NATIVE" --probe "$PROBE")
python3 "$s/verify_reactive.py" "${args[@]}" --report "$TMP/proof.json"
python3 "$s/verify_reactive.py" "${args[@]}" --incoming --report "$TMP/incoming.json"
python3 "$s/export_reactive.py" "$TMP/proof.json" "$TMP/incoming.json" "$TMP/table.json"
cmp "$TMP/table.json" "$s/native-reactive.json"
python3 "$s/verify_incoming_events.py" --database "$DB" --reference "$TMP/events" --folder "$TMP"
python3 "$s/verify_reactive_search.py" "$TMP" --database "$DB" --bundle "$TMP/ref"
cp -r "$OUT/before" "$OUT/after" "$TMP/"
python3 "$s/verify_stationary_replay.py" --reactive --database "$DB" --bundle "$NATIVE" --folder "$TMP"
python3 "$s/verify_stationary_baseline.py" --reactive --database "$DB" --bundle "$NATIVE" --folder "$TMP"
python3 "$s/verify_stationary_replay.py" --reactive --database "$DB" --bundle "$NATIVE" --folder "$TMP" --revision c2e78d9dcd97424443ccc92b050ac49f34a88181
cmp "$TMP/preview.json" "$TMP/replay.json"
python3 scripts/verify_reactive_mutations.py "$OUT"
FOREVER_DATABASE="$DB" GEAR_REPORT_DIR="$TMP/regression" bash scripts/check-gear-editions.sh
python3 scripts/test_gear_acceptance.py
(cd "$OUT" && sha256sum -c SHA256SUMS)
~~~

Свежая проверка на dev создаёт гостевые задания. Для неё использовать отдельный каталог. После обновления dev версия в ответах может отличаться.

~~~bash
python3 "$s/verify_reactive_search.py" "$TMP/live"
python3 "$s/verify_reactive_tank.py" "$TMP/live/tank.json"
node apps/web/scripts/verify-gear-reactive-dev.mjs "$TMP/live/ui"
~~~
