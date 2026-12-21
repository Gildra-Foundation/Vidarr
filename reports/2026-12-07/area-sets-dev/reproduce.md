## Одиночные части комплектов с условиями местности

На DEV для 271207, 271214, 275005, 275006 и 276741 проверены полные карточки, специализация, слот и отсутствие других частей того же комплекта. В WoWSims на ревизии `3e8c0ec07` местность влияет на бонусы четырёх или пяти частей комплектов 2133, 2135 и 2136. Проверка одиночной вещи возможна, только если и у игрока, и у профиля ForeverSims сохраняется изоляция. При получении или потере активного бонуса вторичная проверка отказывается от расчёта. Эффект WoWSims считается отдельно с отключением пересечённых порогов.

Для воспроизведения нужны зафиксированные каталоги, WoWSims с `score` и `set-delta`, отдельные сборки с `--stat-control` и `--item-registry`, ForeverSims с `gildra_score` и распакованный исходный протокол. Переменная `AREA` указывает на папку с дополнением. В исходном протоколе сохраняется прежний срез. Расширенный CSV записывается в отдельную папку.

```bash
f=scripts/forever-auction
python3 "$f/native_sets.py" --wowsims "$WOWSIMS_CHECKOUT"
for name in first repeat
do
  python3 "$f/verify_area_sets.py" --database "$FOREVER_DATABASE" --native "$FOREVER_NATIVE_BUNDLE" \
    --reference "$FOREVER_REFERENCE_BUNDLE" --report "$AREA/$name.json"
done
cmp "$AREA/first.json" "$AREA/repeat.json"
python3 "$f/verify_area_bonuses.py" --database "$FOREVER_DATABASE" --bundle "$STAT_BUNDLE" --report "$AREA/bonuses.json"
python3 scripts/gear_item_coverage.py "$BASE_REPORT" "$FOREVER_DATABASE" --area-sets "$AREA"
python3 "$f/verify_area_gaps.py" --database "$FOREVER_DATABASE" --bundle "$REGISTRY_BUNDLE" --reports "$AREA"
python3 "$f/verify_area_search.py" "$AREA/after" --before "$AREA/before" --native "$FOREVER_NATIVE_BUNDLE" \
  --reference "$FOREVER_REFERENCE_BUNDLE" --database "$FOREVER_DATABASE" --live
python3 scripts/gear_area_audit.py "$AREA"
python3 scripts/verify_area_mutations.py "$AREA"
```

Контрольные выдачи до и после переключения DEV получены в отдельных гостевых сессиях. Для нового сравнения использовать свежую папку с `verify_area_search.py <папка>/before --capture before` на исходной сборке и `verify_area_search.py <папка>/after --capture after` на проверяемой. Для браузера выполнить `node apps/web/scripts/verify-gear-sets-dev.mjs <папка>/ui --area-sets`. Не перезаписывать исходные измерения новой версией сервиса. В автономном аудите закреплены именно эти контрольные выдачи, два полных прогона, таблицы и прямые измерения. При смене каталога или движков сверять данные заново.

Для каждого из 28 сочетаний класса и вещи сравниваются 750 боёв с предметом и 750 с отдельной передачей характеристик в другой процесс ForeverSims. В WoWSims для одиночных частей использованы 120 сценариев по 64 боя. Они проверяют точное равенство выборок в разных местностях. Восемь поисков с пустым выбранным слотом и одним доступным предметом сопоставляются с прямыми расчётами по 750 боёв до и после замены. Отдельная проверка защитного бонуса вычитает значения для каждой одиночной вещи из значения пары и возвращает вклад пустых слотов. Результат сравнивается с прямым вычитанием бонуса из характеристик персонажа.
