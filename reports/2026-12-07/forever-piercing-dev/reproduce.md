
## Пробивание заклинаниями в ForeverSims

Проверка движка рассчитана на уровень 60, одну цель без сопротивления, встроенные профили и одну замену. Встроенный профиль мага использует три единицы на наплечниках 16444. В его таблице DEFAULT_BUILDS отсутствует талант 105812. В переносе учитывается сумма характеристик оставшейся экипировки и замены. В основной симуляции WoWSims сохраняются собственные таланты персонажа. Для старого комплекта с активным пробиванием, неизвестной школы или события при активном эффекте, неподтверждённой строки, комплекта или результата дополнительная оценка отклоняется.

Правило WoWSims 3e8c0ec из sim/core/spell_resistances.go для модели без сопротивления даёт долю p/(p+499). Ниже 1% бонус отсутствует. Для испытанных значений 6–8 возможны добавки 0, 10 и 20 процентов на подходящее попадание. Горение от «Воспламенения» уже учитывает урон исходного критического попадания. Повторно бонус не применяется. Периодическое действие «Огненной глыбы» допускает полную проверку сопротивления. Код находится в локальном расширении Rust. Это сверка двух реализаций модели, независимого игрового доказательства формулы нет.

Для повтора используйте переменные из раздела о 17-м слоте и новую пустую папку OUT. Для check.sh нужны rustc, go, buf, protoc-gen-go. Сборка с диагностикой не устанавливается на DEV.

```bash
s=scripts/forever-auction
mkdir -p "$OUT"
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/stats" --stat-control
sh "$s/piercing-check/check.sh" "$WOWSIMS_SRC" "$FOREVERSIMS_SRC" > "$OUT/grid.txt"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/engine"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/check-engine" --ranged-control
python3 "$s/verify_piercing_engine.py" --baseline "$NATIVE" --bundle "$OUT/engine" --database "$DB" --report "$OUT/stable.json"
common=(--database "$DB" --bundle "$OUT/engine" --diagnostic "$OUT/check-engine" --stats "$OUT/stats")
python3 "$s/verify_native_piercing.py" "${common[@]}" --report "$OUT/casters.json" --specs mage-fire priest-shadow warlock-destruction druid-balance
python3 "$s/verify_native_piercing.py" "${common[@]}" --report "$OUT/other.json" --specs hunter-marksmanship rogue-combat shaman-elemental warrior-fury paladin-retribution
python3 "$s/verify_paladin_piercing.py" "${common[@]}" --reference "$REFERENCE" --report "$OUT/paladin.json"
python3 "$s/export_piercing.py" "$OUT/casters.json" "$OUT/other.json" --paladin "$OUT/paladin.json" | cmp - "$s/native-piercing.json"
python3 "$s/verify_piercing_scope.py" --database "$DB" --bundle "$OUT/engine" > "$OUT/scope.json"
FOREVER_DATABASE="$DB" GEAR_REPORT_DIR="$OUT/regression" bash scripts/check-gear-editions.sh
```

Первая выборка получена с воркером 894c576ec. Для повторной проверки используйте папку before из архива. Восстанавливать старую версию на действующем стенде не требуется.

```bash
python3 "$s/verify_regen_search.py" --piercing "$OUT/after" --capture after
python3 "$s/verify_regen_search.py" --piercing "$OUT/after" --before "$OUT/before" --native "$OUT/engine" --database "$DB" --reference "$REFERENCE" --live
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --piercing
# Сверка готового распакованного архива без симуляторов и сети
python3 scripts/gear_piercing_audit.py "$OUT"
```
