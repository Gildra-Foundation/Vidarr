# Проверка старых отчётов после изменения расового крита и профилей

[Проверка](../../../../../standalone/retail-formulas/verify_fury_reports.py) останавливалась на `race_crit` после `408a47e1`. В двух архивных таблицах сохранилось отключение `CriticalDamage::mountain()`. Теперь тот же бонус дворфа поступает из `self.racial_critical(race)?`. Проверка сначала требует точного совпадения имени, файла и обоих старых фрагментов, затем находит единственное актуальное место замены. В режиме `--mutate` для сравнения меняются только эти четыре поля одной строки в памяти. Весь остальной отчёт, включая статусы и имена тестов, должен совпасть побайтно.

Та же проверка выявила ещё две исчезнувшие строки после `73a2e84e`. Для `optional_slot` и `hide_omnium` зафиксировали новые места проверки обязательного слота и сохранения исключённых рун. Старое условие `partial_variant` осталось в проверке метаданных профиля. Его сопоставили с точным сравнением надетого предмета.

[Вывод](verify.txt) побайтно совпал с [архивом](../intake/evidence.txt). Архивы оставлены без изменений. [Все 38 тестов Python](tests.txt) прошли. Четыре новых теста проверяют подмены архивных полей, описания действующей мутации, результатов повторного запуска, пропажу и дублирование мест замены. Для проверки формата повторного запуска использованы старая таблица и строка `race_crit` из [уже скомпилированной серии](../racial-paths/mutations.csv). Новых сборок Rust, запусков `--mutate` и расчётов DPS здесь нет.

## Воспроизведение

Из `standalone/retail-formulas`, CPython 3.11.2, исходное дерево `4773db40` с этим изменением.

```sh
set -eu
d=../../docs/gildra-engine/fury-rotation/hybrid
r="$d/racial-verification"
out=$(mktemp -d)
sha256sum -c "$r/inputs.sha256"
python3 -B verify_fury_reports.py > "$out/verify.txt"
cmp "$d/intake/evidence.txt" "$out/verify.txt"
cmp "$r/verify.txt" "$out/verify.txt"
PYTHONPATH=.:"$d/bound-verification" python3 -B -m unittest -v test_audit_fury_hybrid_coverage test_extract_fury_static test_measure_fury_static_screen test_measure_gear_pairs test_measure_gear_selection test_mutate_fury test_verify_fury_reports test_fury_stream test_bound_verification
```
