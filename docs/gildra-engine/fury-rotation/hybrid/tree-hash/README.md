# Проверка версии дерева талантов при загрузке

Версия формата 2, специализация 72. База кода `62f29e85`. Функция `decode_pinned` сравнивает 16 байт идентификатора с доверенным экспортом до разбора узлов входной сборки. Обе строки должны проходить строгую проверку формата.

| Профиль | Идентификатор в порядке чтения | Условие допуска |
| --- | --- | --- |
| Элкардия | `92c50ed2d1c8cf709d5bec22e17167dd` | Совпадение всех 128 бит |
| MID1, MID2 | Все байты нулевые | Точное совпадение строки `talents` с сохранённой |

У MID1 и MID2 строка одинакова. Нулевой идентификатор не подтверждает версию дерева. Эталон нужно получать из независимого источника данных. Совпадение заголовка само по себе не доказывает допустимость маршрута по дереву или поддержку талантов. Omnium проверяется отдельно.

Все 128 изменений одного бита в экспорте Элкардии сохраняют набор выбранных узлов при обычном чтении. Строгая проверка отвергла каждое изменение. Проверены также две синтетические перестановки заголовков, неверная специализация, лишнее заполнение и прежние правила чтения архива. Версии инструментов, контрольные суммы и вывод тестов сохранены в [tests.txt](tests.txt).

## Повторение из `standalone/retail-formulas`

```sh
rustc --version
cargo --version
sha256sum ../fury-poc/hero.simc ../fury-poc/inputs/MID1.simc ../fury-poc/inputs/MID2.simc tests/loadouts.csv tests/exports.csv
cargo test --locked --offline --lib loadout::tests
cargo test --locked --offline --test loadouts
out=$(mktemp -d)
CARGO_PROFILE_TEST_DEBUG=0 python3 -B - --suite pin "$out/mutations.csv" <<'PY'
import mutate_fury as m
m.SUITES["pin"] = (("loadout::tests::",), [
    ("skip_hash", "loadout.rs", "candidate.hash != expected", "false"),
    ("accept_unknown", "loadout.rs", "expected == [0; 16]", "false"),
    ("reject_archive", "loadout.rs", "if text == reference", "if false"),
    ("legacy_padding", "loadout.rs", "parse(candidate, false)", "parse(candidate, true)"),
])
raise SystemExit(m.main())
PY
diff -u ../../docs/gildra-engine/fury-rotation/hybrid/tree-hash/mutations.csv "$out/mutations.csv"
```

[Все четыре мутации](mutations.csv) скомпилировались и привели к падению тестов. Обнаружены пропуск сравнения, разрешение произвольного нулевого идентификатора, отказ при точном совпадении архивного профиля и допуск лишнего заполнения. До изменений и после восстановления прошли все три модульных теста. Проверка не измеряет скорость и точность DPS.
