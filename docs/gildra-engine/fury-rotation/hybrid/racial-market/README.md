# Допуск экипировки для 14 расовых записей Fury

[Проверены](views.csv) 28 сочетаний расы и уровня на 14 рынках в пяти снимках ЕС и США. Все 428 022 строки классифицированы для каждого сочетания. Сводки по 224 прежним сочетаниям рынка и профиля совпали целиком. Добавлено 168. Поиск пар и границы памяти здесь относятся только к шлему и нагруднику при бюджете 12 500 000 медных монет. DPS и окончательный выбор отдельно проверяются через CLI.

У Draenei, обоих Dracthyr, обоих фракционных Pandaren и Kul Tiran индивидуальные биты M70 и фракции. Нейтральный Pandaren по-прежнему должен пройти три бита без выбора стороны. [Аудит](../racial-gaps/README.md) объясняет различия клиентских и внутренних ID. Сохранены первые три индекса контролей. Вторая половина массива профилей сместилась, для идентификации между версиями нужны имя расы и уровень. Кэш вариантов теперь отмечает обработанные профили битами `u64` с проверкой вместимости при сборке, маски слотов остаются `u16`.

На 81 уровне среди новых профилей наибольшая выборка составила 282 лота и 4 437 различных сумм характеристик пар. На 90 уровне максимумы 351 и 5 921. Ранее заложенных максимумов для каждого уровня достаточно. Резерв покрывает также все одиночные покупки и исходный комплект.

[Замер аллокатора](allocations.csv) при удержании всех 392 результатов подготовки дал 2,01 МиБ при резерве 4,67 МиБ. Наибольший прирост пикового объёма выделенной памяти при подготовке одного рынка 30,07 МиБ. Это данные выделений внутри процесса. Показатель RSS всего запроса здесь не измерялся. [Проверены](limits.txt) приём точной границы резерва и отказ на один байт ниже неё для обоих режимов.

[Прошли](tests.txt) 58 библиотечных тестов и отдельно контроль владения для трёх исходных персонажей. Включены 4 096 комбинаций масок с seed `0x5bad2265` для 28 сочетаний, 512 наборов запросов с seed `0x7a51dca8` и проверка общего кэша. [Все восемь мутаций](mutations.csv) обнаружены четырьмя тестами допуска, контроль до и после замен чистый. Среди изменений подставлены клиентский ID 70, неверные стороны и биты, возврат к 16 индексам в кэше.

## Повтор из корня Vidarr

Rust 1.100.1, Python 3.11.2, GNU sed, Linux x86_64. Срез `f1b68fe1` с изменениями `catalog.rs`, `intake.rs` и `reservations.rs` этого коммита. Скрипт мутаций использует изолированные копии рынка. Контроль сумм сверяет также историю [16 сочетаний](../independent-bounds/views.csv).

```bash
set -euo pipefail
b="$PWD/docs/gildra-engine/fury-rotation/hybrid/racial-market"
o=$(mktemp -d)
sha256sum -c "$b/inputs.sha256"
cd standalone/retail-market
export CARGO_TARGET_DIR="$o/build"
cargo test --release --locked --offline --lib -- --test-threads=2 --nocapture > "$o/tests"
cargo test --release --locked --offline --lib -- --ignored --nocapture > "$o/owned"
{ head -1 "$b/../independent-bounds/views.csv"; grep '^support,' "$o/tests" | cut -d, -f2-; } > "$o/views.csv"
cmp "$b/views.csv" "$o/views.csv"
CARGO_BUILD_JOBS=2 CARGO_PROFILE_TEST_DEBUG=0 CARGO_TARGET_DIR="$o/mut" python3 -B "$b/mutations.py" > "$o/mutations.csv"
cmp "$b/mutations.csv" "$o/mutations.csv"
python3 -B "$b/check.py" | diff -u "$b/check.txt" -
```

Для измерения памяти использован [измеритель](../independent-bounds/probe.rs) с заменой размера партии и числа результатов. Библиотека для повторения готовится в отдельном каталоге. В замере использовалась та же release-библиотека, что для тестов CLI. Время подготовки плана меняется с нагрузкой.

```bash
cargo build --release --locked --offline --lib
sed -e 's/\b16\b/28/g' -e 's/\b224\b/392/g' "$b/../independent-bounds/probe.rs" > "$o/probe.rs"
flags=()
for dir in "$o"/build/release/build/*/*/out; do flags+=("-Ldependency=$dir"); done
rustc -O --edition 2021 --extern retail_market="$o/build/release/libretail_market.rlib" "${flags[@]}" "$o/probe.rs" -o "$o/probe"
args=$(awk -F, 'NR>1 && !seen[$1,$2]++ {print $1"/"$2}' "$b/views.csv")
"$o/probe" $args > "$o/allocations.csv" 2> "$o/limits.txt"
cmp "$b/allocations.csv" "$o/allocations.csv"
diff -u <(tail -n +2 "$b/limits.txt") <(tail -n +2 "$o/limits.txt")
```
