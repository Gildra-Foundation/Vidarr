## Пассивные эффекты Forever · расширенная сверка

Первые 19 предметов воспроизводятся по инструкции из docs/forever/gear-transfer.md на коммите `a02a3c96a`. Новая проверка добавляет восемь предметов. Для первого набора нужны исходные отчёты a.json, b.json и effects.json из архива forever-utility-dev. Интерфейс скрывает дополнительный результат за пределами проверенного сочетания предмета, слота, профиля и боя. Предупреждение о неполном учёте эффекта остаётся видимым.

Два кольца увеличивают скорость передвижения. Два предмета меняют «Обшаривание карманов» и «Отвлечение». Остальные эффекты влияют на восстановление здоровья, скорость, взлом замков и угрозу. Проверка касается только урона по одной неподвижной цели за 120 секунд. Для предмета 13505 в каталоге отсутствует вектор постоянных характеристик. В этом случае сравниваются состав экипировки, диапазон урона, скорость, результаты инструментированной и обычной сборки. Пустая поправка к характеристикам не передаётся.

Переменная PREVIOUS указывает на распакованный архив forever-utility-dev, REPORT на forever-utility-extra-dev, OUT на новый рабочий каталог. Понадобятся исходники WoWSims Forever 3e8c0ec07c76c20a0ca36284ecfc42a236276aa2, ForeverSims ea291ead6723893c4e491197b2b6eb0fcb7b35a7 и база из FOREVER_DATABASE. Из корня репозитория запустить команды ниже.

```bash
set -eu
s=scripts/forever-auction
mkdir -p "$OUT"
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/ref" --utility-control
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/registry" --item-registry
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/diag" --health-control
python3 scripts/gear_effect_backlog.py --database "$FOREVER_DATABASE" --wowsims "$WOWSIMS_SRC" --bundle "$OUT/registry" --remaining "$PREVIOUS/remaining.csv" | cmp - "$REPORT/effects.json"
args=(--database "$FOREVER_DATABASE" --bundle "$OUT/engine")
for group in a b; do
  if [[ $group == a ]]; then
    specs=(druid-balance mage-fire shaman-elemental warrior-fury paladin-retribution)
  else
    specs=(hunter-marksmanship priest-shadow rogue-combat warlock-destruction)
  fi
  python3 "$s/verify_utility.py" "${args[@]}" --additional --reference "$OUT/ref" --control "$OUT/diag" --report "$OUT/$group.json" --specs "${specs[@]}"
  python3 "$s/replay_utility.py" "${args[@]}" --additional --report "$OUT/placements-$group.json" --specs "${specs[@]}"
  cmp "$OUT/$group.json" "$REPORT/$group.json"
  cmp "$OUT/placements-$group.json" "$REPORT/placements-$group.json"
done
python3 "$s/export_utility.py" --effects "$PREVIOUS/effects.json" "$PREVIOUS/a.json" "$PREVIOUS/b.json" "$OUT/a.json" "$OUT/b.json" | cmp - "$s/native-utility.json"
python3 "$s/replay_utility.py" "${args[@]}" --scope --report "$OUT/scope.json"
cmp "$OUT/scope.json" "$REPORT/scope.json"
search=(--additional --before "$REPORT/before" --native "$OUT/engine" --database "$FOREVER_DATABASE" --reference "$OUT/ref")
python3 "$s/verify_utility_search.py" "$OUT/preview" "${search[@]}"
cmp "$OUT/preview/replay.json" "$REPORT/preview/replay.json"
```

Семь гостевых заданий и пять отдельных проверок в браузере используют только DEV. Для точного совпадения с архивом нужна та же версия сервиса.

```bash
python3 "$s/verify_utility_search.py" "$OUT/after" --additional --capture
python3 "$s/verify_utility_search.py" "$OUT/after" "${search[@]}" --live
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --utility-extra
```

Для проверки распакованного архива без сети выполнить из корня проекта следующие команды.

```bash
python3 scripts/gear_utility_extra.py "$REPORT"
python3 scripts/verify_utility_mutations.py --additional "$REPORT" | cmp - "$REPORT/mutations.json"
(cd "$REPORT" && sha256sum -c SHA256SUMS)
```
