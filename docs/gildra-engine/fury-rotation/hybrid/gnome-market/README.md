# Гномы и общая проверка экипировки для 16 расовых записей

Профиль `race=gnome` получает ID 7, бит 6 Альянса, базовую силу 189 или 617 на уровнях 81 и 90. Nimble Fingers `92680#1` даёт ×1,01 к скорости после конверсии рейтинга. Это одно умножение, выборки не требуются. Ключ расчёта отличает гнома от гоблина той же скорости из-за [предела ярости](../gnome-cap/README.md). Параметр времени разрешён только [ночным эльфам](../elune/README.md). Внутренние индексы представлений рынка сдвинулись, между версиями сопоставляйте по расе и уровню.

## Покрытие

* [448 записей](views.csv) охватывают 14 рынков в пяти снимках США и ЕС, по 32 представления рынка. Для каждого представления разобраны все 428 022 строки, включая отказы. Сводки прежних 392 сочетаний совпали, добавлено 56. У гномов и ночных эльфов максимум 282 лота на уровне 81 и 351 на 90. Различных сумм характеристик пар максимум 4437 и 5921. Резерв учитывает все одиночные покупки и исходный комплект.
* Бюджет 12 500 000 медных монет. Здесь проверены допуск и варианты шлема и нагрудника. Это не рейтинг во всех слотах. Тест CLI на рынке США 1151 передал 34 профиля через одну подготовку 32 представлений. День и ночь используют общий каталог, при этом оценки различаются. Стороннего эталона DPS в задаче нет.
* [Измеритель](allocations.csv) удержал 448 подготовленных результатов в 2,29 МиБ при резерве 5,33 МиБ. Пиковое приращение при подготовке одного рынка 30,07 МиБ. Это данные аллокатора, пиковый RSS процесса здесь не измерялся. [Границы допуска](limits.txt) проверены с шагом в один байт.
* [Проверки](tests.txt) включают 45 тестов ядра, 58 рынка, отдельно один длительный тест исходных контролей и 4 CLI. Генератор характеристик с seed 0x705eed дал 16 384 случая с двумя уровнями и двумя вариантами талантов, из них 1024 гнома. Для профилей проверены все 2176 сочетаний режима, уровня и набора необязательных слотов.
* Из 12 скомпилированных мутаций тесты убили 11. [Проверка формул](stats.csv) обнаружила подмену базовой силы, потерю скорости, смешивание с гоблином и неверный ID. [Рыночная проверка](mutations.csv) обнаружила пять ошибок масок и режима. Выжил `wrap_cache` с индексом по модулю 16. Для текущих 16 рас это эквивалентная замена, поскольку у каждого уровня отдельная таблица и в ней индексы 0–15 либо 16–31. Подтверждение на [двух дополнительных мутациях](boundary.csv) с модулем 15 и объединением последних двух индексов. Обе нарушили счётчик уникальных вариантов и были убиты. Код сохраняет полные индексы в маске u64.

## Повтор

Запуск из корня Vidarr на ревизии добавления отчёта. Linux x86_64, Rust 1.100.1, Python 3.11.2, GNU sed, локальные зависимости Cargo. Использована копия `d2962874` с файлами из списка контрольных сумм. У проверенного `mutate_fury.py` отличается перенос одной строки от версии f333f2d7, синтаксические деревья сверены и совпадают.

```bash
set -euo pipefail
b="$PWD/docs/gildra-engine/fury-rotation/hybrid/gnome-market"
o=$(mktemp -d)
sha256sum -c "$b/inputs.sha256"
git archive d2962874 standalone/retail-formulas standalone/retail-market standalone/fury-poc packages/gear-core | tar -xf - -C "$o"
awk '$2 ~ /^standalone\// {print $2}' "$b/inputs.sha256" | xargs cp --parents -t "$o"
ln -s "$PWD/apps" "$PWD/docs" "$o/"
export CARGO_TARGET_DIR="$o/target" CARGO_BUILD_JOBS=2 CARGO_PROFILE_TEST_DEBUG=0
cd "$o/standalone/retail-formulas"
cargo test --locked --offline --lib -- fury::equipped:: fury::profile:: fury::rotation::hybrid::reuse:: fury::static_priority:: fury::rage::
python3 -B "$b/stats.py" "$o/stats.csv" --suite gnome
diff "$b/stats.csv" "$o/stats.csv"
cd ../retail-market
cargo test --release --locked --offline --test independent -- --test-threads=1
cargo test --release --locked --offline --lib -- --test-threads=2 --nocapture > "$o/all.test"
cargo test --release --locked --offline --lib -- --ignored --nocapture
{ head -1 "$b/../racial-market/views.csv"; grep '^support,' "$o/all.test" | cut -d, -f2-; } > "$o/views.csv"
cmp "$b/views.csv" "$o/views.csv"
# Ожидается явный отказ исходного раннера из-за известной эквивалентной мутации.
if CARGO_TARGET_DIR="$o/mut" python3 -B "$b/mutations.py" > "$o/mutations.csv"; then exit 1; fi
cmp "$b/mutations.csv" "$o/mutations.csv"
CARGO_TARGET_DIR="$o/mut" python3 -B "$b/mutations.py" --boundary > "$o/boundary.csv"
cmp "$b/boundary.csv" "$o/boundary.csv"
cargo build --release --locked --offline --lib
sed -e 's/\b16\b/32/g' -e 's/\b224\b/448/g' "$b/../independent-bounds/probe.rs" > "$o/probe.rs"
flags=()
for dir in "$o"/target/release/build/*/*/out; do flags+=("-Ldependency=$dir"); done
rustc -O --edition 2021 --extern retail_market="$o/target/release/libretail_market.rlib" "${flags[@]}" "$o/probe.rs" -o "$o/probe"
args=$(awk -F, 'NR>1 && !seen[$1,$2]++ {print $1"/"$2}' "$b/views.csv")
"$o/probe" $args > "$o/allocations.csv" 2> "$o/limits.txt"
cmp "$b/allocations.csv" "$o/allocations.csv"
diff -u <(tail -n +2 "$b/limits.txt") <(tail -n +2 "$o/limits.txt")
python3 -B "$b/check.py" | diff -u "$b/check.txt" -
```
