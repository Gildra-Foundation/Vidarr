# Проверка левой руки и всех классов Forever

Выпуск DEV 6bf06f881. Для воина проверены 7726, 13375 и 274608, для охотника 17738. Оценка щитов относится к профилю без входящих атак. В тесте на блоки персонаж повёрнут к противнику и назначен танком. Яд когтя проверен у воина и разбойника, у охотника проверена ротация без ближних атак. Смена цели или назначение танком исключают вторичную оценку.

Исходные данные и зависимости описаны в [инструкции для правой руки](gear-trigger-dev.md). Использовать новый пустой OUT. REF указывает на каталог с основным score. Для проверки сигнатуры урона нужна диагностическая сборка текущего выпуска.

```sh
set -eu
s=scripts/forever-auction
mkdir -p "$OUT"
sh "$s/reference/build.sh" "$WOWSIMS" "$OUT/ref" --defense-control
sh "$s/build-engine.sh" "$FOREVERSIMS" "$OUT/probe" --melee-control
python3 "$s/verify_shield_events.py" --database "$DB" --probe "$OUT/ref/score-defense" --folder "$OUT"
python3 "$s/verify_shield_native.py" --database "$DB" --bundle "$ENGINE" --probe "$OUT/probe" --folder "$OUT"
python3 "$s/export_shield_controls.py" "$OUT"
cmp "$OUT/table.json" "$s/native-shield-controls.json"
python3 "$s/verify_shield_search.py" "$OUT" --database "$DB" --bundle "$REF"
```

В OUT скопировать каталог before из отчёта forever-shields-dev. Исходные ответы получены в версии fbfd10aa1. На DEV версии 6bf06f881 выполнить повторный прогон.

```sh
python3 "$s/verify_shield_replay.py" --database "$DB" --bundle "$ENGINE" --folder "$OUT"
python3 "$s/verify_shield_search.py" "$OUT/after"
python3 "$s/verify_shield_replay.py" --database "$DB" --bundle "$ENGINE" --folder "$OUT" --revision "$(git rev-parse 6bf06f881)"
cmp "$OUT/preview.json" "$OUT/replay.json"
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --shield-pool
```

Для новой проверки классов запустить verify_dev_gear.py с путём к новой папке и сохранить срез цен на момент выполнения смешанного запроса. Для воспроизведения исторической цены использовать каталог classes из распакованного архива REPORT. Время цен, регион и номер аукциона должны совпадать.

```sh
python3 "$s/verify_mixed_snapshot.py" --database "$DB" --reference "$REF" --reports "$REPORT/classes"
python3 "$s/verify_dev_winners.py" --database "$DB" --reference "$REF" --native "$ENGINE" --reports "$REPORT/classes"
PYTHONPATH=scripts python3 -c 'from pathlib import Path; import sys,gear_shield_audit; gear_shield_audit.audit(Path(sys.argv[1]))' "$REPORT"
```
