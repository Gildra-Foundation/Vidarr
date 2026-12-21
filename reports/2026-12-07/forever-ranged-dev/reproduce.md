## Слот дальнего боя и точность малых значений DPS

Для контрольных профилей мага, жреца, чернокнижника, воина и разбойника выполнены отдельные проверки слота 17. В диагностической сборке ForeverSims счётчик регистрирует начало каждого боя и каждое обращение к `ranged_outcome`. В 40 сочетаниях профиля и предмета счётчик атак остался на нуле во всех 750 боях. Сравниваются все результаты, характеристики и неразрешённые эффекты при трёх способах передачи предмета. Первый сохраняет все параметры. Второй вводит характеристики через отдельный канал при нейтральной строке. Третий убирает урон, скорость и школу жезла. Для охотника требуется положительный счётчик и изменение результатов при снижении урона. В рабочий воркер входит обычная сборка.

В исходном профиле ForeverSims слот пуст. Повторить расчёт можно только при точном совпадении предмета, слота, профиля с заменой и результата каждого боя. Для 274160 дополнительно проверяется вклад 40 единиц брони. У разбойника оценки расходятся, для этого сочетания сравнение недоступно. У 13534 есть пробивание заклинаниями. Отключать его для всех профилей нельзя. Проверка WoWSims отдельно повторяет уровни 0, 5 и 6, затем удаляет вклад ровно одного предмета. В семи случаях исходная экипировка несовместима. Повтор с изменённой соседней ячейкой записывается отдельно, в обеих половинах пары она одинакова.

Для малых значений DPS и стандартной ошибки выводятся две значащие цифры, если значение меньше единицы последнего обычно показываемого разряда. Для абсолютных значений ниже 0,00001 используется научная запись. Результаты симуляторов, критерий выбора и цена от форматирования не зависят.

Для воспроизведения нужны закреплённые сборки, обычный движок `NATIVE`, контрольный `REFERENCE` с WoWSims и каталог `DB`. Порядок запуска из корня репозитория приведён ниже.

```bash
set -euo pipefail
s=scripts/forever-auction
mkdir -p "$OUT"
sh "$s/build-engine.sh" "$FOREVERSIMS_SRC" "$OUT/ranged" --ranged-control
sh "$s/reference/build.sh" "$WOWSIMS_SRC" "$OUT/stats" --stat-control
measure() {
  local key=$1
  shift
  python3 "$s/verify_passive_ranged.py" --bundle "$NATIVE" --database "$DB" --diagnostic "$OUT/ranged" \
    --reference "$REFERENCE" --stats "$OUT/stats" --report "$OUT/$key.json" --specs "$@" | tee "$OUT/$key.log"
}
measure caster mage-fire priest-shadow warlock-destruction
measure other hunter-marksmanship warrior-fury rogue-combat druid-balance paladin-retribution shaman-elemental
grep '^REJECT' "$OUT/other.log" > "$OUT/declined.txt"
python3 "$s/export_passive_ranged.py" "$OUT/caster.json" "$OUT/other.json" | cmp - "$s/native-passive-ranged.json"
python3 "$s/verify_passive_scope.py" --bundle "$NATIVE" --database "$DB" > "$OUT/scope.json"
for key in full repeat; do
  python3 "$s/verify_passive_scope.py" --bundle "$NATIVE" --database "$DB" --replay > "$OUT/$key.json"
done
cmp "$OUT/full.json" "$OUT/repeat.json"
python3 "$s/verify_spell_piercing.py" --reference "$REFERENCE" --stats "$OUT/stats" --database "$DB" --report "$OUT/piercing-pairs.json"
FOREVER_DATABASE="$DB" GEAR_REPORT_DIR="$OUT/regression" bash scripts/check-gear-editions.sh
```

Первая выборка сделана с воркером a9a823f7e. Для неё требуется исходная версия DEV. Повторная выборка с воркером 894c576ec и два прогона интерфейса хранятся отдельно. Первый интерфейс соответствует веб-версии 2d04061b6 и проверкам из 894c576ec, второй версии f0df28ac9. Переустанавливать исторические версии на работающий стенд для проверки архива не требуется.

```bash
python3 "$s/verify_regen_search.py" --passive-ranged "$OUT/before" --capture before
python3 "$s/verify_regen_search.py" --passive-ranged "$OUT/preview" --before "$OUT/before" --native "$NATIVE" --database "$DB" --reference "$REFERENCE"
# После обновления воркера
python3 "$s/verify_regen_search.py" --passive-ranged "$OUT/after" --capture after
python3 "$s/verify_regen_search.py" --passive-ranged "$OUT/after" --before "$OUT/before" --native "$NATIVE" --database "$DB" --reference "$REFERENCE" --live
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/ui" --passive-ranged
# После обновления веб-приложения
node apps/web/scripts/verify-gear-sets-dev.mjs "$OUT/web/ui" --passive-ranged
```

Проверка распакованного архива без доступа в сеть выполняется двумя командами.

```bash
python3 scripts/gear_passive_audit.py "$OUT"
python3 scripts/verify_passive_mutations.py "$OUT"
```
