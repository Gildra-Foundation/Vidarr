### Повтор проверки трёх сценариев Retail

Сначала пересчитываем выбор из распакованного архива. Для этих команд нужны Python и корень репозитория.

```bash
python3 scripts/gear_tank_mixed.py "$REPORT" --live isolated
python3 scripts/gear_tank_mixed.py "$REPORT" --live dev
node --experimental-transform-types --import ./apps/web/tests/auction/resolve.mjs apps/web/scripts/verify-tank-probes.mjs "$REPORT"
python3 scripts/verify_tank_stream_mutations.py "$REPORT" | cmp - "$REPORT/mutations.json"
```

Первый расчёт с раздельными атаками хранится в tank-direct-alternatives.json, первоначальные ответы приложения в tank-alternatives.json. Проверка сверяет их с зафиксированной контрольной суммой и исходным ранжированием. Для повторения новых расчётов нужны эти два файла, проверенная сборка SIMC, исходные снимки двух персонажей в inputs и доступ к контейнеру симуляции DEV. Переменная ROTATION_WORKER_URL должна указывать на адрес этого контейнера. Персональные данные в архив не входят. Для сверки сохранённых измерений с изолированной сборкой используются isolated268.json и isolated581.json.

```bash
set -eu
mkdir -p "$out"
cp "$REPORT"/tank-{direct-,}alternatives.json "$out/"
for name in first repeat; do
  python3 scripts/verify_tank_alternatives.py "$SIMC" "$inputs" "$out/$name.json" --mixed
done
python3 scripts/verify_mixed_seeds.py "$SIMC" "$inputs" "$out/seeds.json"
for kind in melee magic; do
  python3 scripts/verify_mixed_seeds.py "$SIMC" "$inputs" "$out/$kind.json" --kind "$kind"
done
python3 scripts/expand_tank_streams.py "$SIMC" "$inputs" "$out"
node --experimental-transform-types --import ./apps/web/tests/auction/resolve.mjs \
  apps/web/scripts/verify-tank-alternatives.mjs "$inputs" "$out"
python3 scripts/gear_tank_mixed.py "$out" --live dev
python3 scripts/verify_tank_stream_mutations.py "$out"
```

Сценарии для одной цели длятся 120 секунд. Автоатаки и огненное заклинание проверяются по отдельности и вместе. В совместном случае движок выполняет 58 автоатак и 17 заклинаний на контрольных профилях. Для смешанного боя используются пять фиксированных последовательностей, каждая с 749 замерами после прогрева. У всех серий одинаковый вес. Настройка точности для DPS на расчёты танков не влияет. Короткие серии из 99 боёв пропустили ухудшение у обоих танков при замене на 159327, поэтому такие старые результаты исключены из маршрута. Для пяти независимых серий стандартная ошибка среднего равна корню из суммы квадратов ошибок серий, делённому на пять. Для разницы до и после замены применяется консервативная граница 1,96 суммы стандартных ошибок. Она приблизительна. Увеличение урона за этой границей, смерть или недостающий результат в любом из сценариев исключают замену из маршрута. Для одиночных атак дополнительные четыре последовательности используются только при независимой проверке.

Файлы старого формата с двумя боями можно читать. Команда verify-farm-tank-routes.mjs проверяет, что все 17 старых сравнений исключены из маршрута до пересчёта.
