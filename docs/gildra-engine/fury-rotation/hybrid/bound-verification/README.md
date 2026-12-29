# Проверка версии дерева после привязки рангов к уровню

После `184c7502` общий [проверяющий скрипт](../../../../../standalone/retail-formulas/verify_fury_reports.py) прерывался на старом вызове `parse(candidate, false)`. В [декодере](../../../../../standalone/retail-formulas/loadout.rs) проверка кандидата перешла в `decode_bound`. Флаг строгого формата остался вторым аргументом, а третий передаёт ограничение ранга и правило бесплатной выдачи.

Для [архивной серии](../tree-hash/mutations.csv) проверяются имя мутации, файл, исходный и изменённый фрагменты. Только после точного совпадения всех четырёх полей проверяющий скрипт сопоставляет изменение `parse(candidate, false) → parse(candidate, true)` с `parse_bound(candidate, false, limit) → parse_bound(candidate, true, limit)`. В рабочей части исходника каждое место должно встречаться ровно один раз. В старом отчёте осталось четыре мутации, в архивной сводке по всем сериям импорта осталось 38.

В [новом прогоне](mutations.csv) тесты обнаружили **6 из 6** изменений. Каждое скомпилировано отдельно во временной копии Rust-крейта. В каждой версии выполнены одни и те же три теста `loadout::tests::`. Исходная и восстановленная версии прошли все три.

| Проверка | Мутации | Обнаружено |
|---|---|---|
| Сравнение идентификатора дерева и правила для нулевого идентификатора | `skip_hash`, `accept_unknown`, `reject_archive` | 3 из 3 |
| Лишнее заполнение в строке нового кандидата | `legacy_padding` | 1 из 1 |
| Дополнительные проверки заполнения при совпадении строк и при чтении эталона | `equal_padding`, `reference_padding` | 2 из 2 |

[Все 34 теста Python](tests.txt) прошли. [Два новых теста](test_bound_verification.py) проверяют подмену фрагментов в обеих сериях, повреждение результатов, исчезновение или дублирование места замены. Вывод обычной проверки побайтно совпал с [архивной сводкой](../intake/evidence.txt). Числа DPS и времени в сводке относятся к прежним измерениям. Здесь проверялись импорт и воспроизводимость отчёта. Боевые расчёты и сторонние симуляторы не запускались.

## Воспроизведение

Из `standalone/retail-formulas` на Linux с Rust и Cargo 1.100.1, CPython 3.11.2. [Контрольные суммы](inputs.sha256) фиксируют входы, код проверки и таблицу новой серии. Обычная проверка читает готовые таблицы. Последние две команды пересобирают мутации и сравнивают результаты.

```bash
set -eu
d=../../docs/gildra-engine/fury-rotation/hybrid
r="$d/bound-verification"
out=$(mktemp -d)
sha256sum -c "$r/inputs.sha256"
python3 -B verify_fury_reports.py > "$out/verify.txt"
cmp "$d/intake/evidence.txt" "$out/verify.txt"
PYTHONPATH=.:"$r" python3 -B -m unittest -v test_audit_fury_hybrid_coverage test_extract_fury_static test_measure_fury_static_screen test_measure_gear_pairs test_measure_gear_selection test_mutate_fury test_verify_fury_reports test_fury_stream test_bound_verification
PYTHONPATH=. CARGO_BUILD_JOBS=2 CARGO_PROFILE_TEST_DEBUG=0 python3 -B "$r/mutations.py" --suite pin "$out/mutations.csv"
diff -u "$r/mutations.csv" "$out/mutations.csv"
```
