# Воспроизведение

Для сверки распакованного архива запустить из корня проекта с Python 3.11 или новее. REPORT указывает на каталог с отчётом.

```bash
set -eu
python3 scripts/gear_expertise_audit.py "$REPORT"
python3 scripts/verify_expertise_mutations.py "$REPORT"
(cd "$REPORT" && sha256sum -c SHA256SUMS)
```

Повторные измерения требуют нового каталога OUT, базы DB с контрольной суммой из table.json и двух репозиториев симуляторов на указанных там ревизиях. Для сборки нужны Rust, Go и инструменты Protocol Buffers.

```bash
set -eu
s=scripts/forever-auction
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/stats" --stat-control
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/probe" --melee-control
python3 "$s/verify_expertise.py" --database "$DB" --bundle "$OUT/stats" --report "$OUT/results.json"
for i in 18392 13163 280059;do
  python3 "$s/verify_expertise_seeds.py" --database "$DB" --bundle "$OUT/stats" --folder "$OUT/seeds" --ident "$i"
  cmp "$REPORT/seeds/$i.json" "$OUT/seeds/$i.json"
done
python3 "$s/verify_passive_expertise.py" --database "$DB" --bundle "$OUT/engine" --diagnostic "$OUT/probe" --primary "$OUT/results.json" --report "$OUT/table.json"
python3 "$s/verify_expertise_ranking.py" --database "$DB" --bundle "$OUT/stats" --report "$OUT/rank.json"
cp "$REPORT"/{before,spire,before-after,spire-after}.json "$OUT"
python3 "$s/verify_expertise_replay.py" --database "$DB" --bundle "$OUT/engine" --folder "$OUT" --revision 2c1991eef61277d224f5e2617700118cb1a964a9
for name in rank results table replay;do cmp "$REPORT/$name.json" "$OUT/$name.json";done
```

Повтор на текущем dev использует тестового персонажа и гостевые сессии. Для снимков нужны Playwright и Chromium.

```bash
python3 "$s/verify_expertise_search.py" "$OUT/hold-live.json"
python3 "$s/verify_expertise_search.py" "$OUT/spire-live.json" --zone blackrock-spire
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --expertise
```
