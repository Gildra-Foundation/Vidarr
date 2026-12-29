# Почему у Mountain Thane менялся урон молний при совместном расчёте

У двух вариантов одинаковые характеристики и таланты за исключением Conductivity (136069). При действующем Thunder Rend в обоих вариантах старый код менял базовый вариант A на B, сохраняя исходные коэффициенты [1, B/A]. В результате первый получал молнии B, а второму прибавка доставалась дважды. На [контрольном примере](before.txt) без Conductivity получилось 283,806835 вместо 256,783436 DPS от молний. Расхождение в этом компоненте +10,52%. Здесь измеряется зависимость от порядка расчёта при одинаковом входе. Это не сравнение с игрой.

Теперь при совместном расчёте Thane множители всегда относятся к первоначальному варианту. Выбор представителя с Rend требуется только Slayer, где разрешено объединять варианты с пассивным кровотечением и без него. Для Thane признак уже входит в ключ. Дополнительного расчёта для исправления не требуется. На обычное сравнение предметов в рамках одного набора талантов с постоянным Conductivity описанное различие множителей не распространяется.

[Регрессия](../../../../../standalone/retail-formulas/fury/rotation/hybrid/horizon/slayer/dynamic/rend_sharing.rs) проверяет, что ветка с повторным использованием действительно активна. Две расы (орк и пандарен), два порядка, три пары seed и длительности (737 и 23 с, 314 и 14,95 с, 685 и 37,62 с), две сборки, 32 группы. Все 24 результата [прошли](after.txt). Для общего и раздельного расчётов проверяются молнии, Rend, итоговый DPS, последний интервал и стандартная ошибка с допуском 10⁻¹⁰ × max(1, |контроль|). Все поля общего расчёта дополнительно совпадают при одном и трёх работниках. Это точечный контрпример. Совместное действие всех талантов ещё требует проверки.

## Воспроизведение

Из `standalone/retail-formulas` на коммите отчёта, Rust 1.100.1, Linux x86_64. Сначала проверяем исправленный вариант. Затем во временной копии возвращаем прежнее условие, оставляя тот же тест. Ожидается именно провал проверки чисел.

```bash
set -euo pipefail
v=../../docs/gildra-engine/fury-rotation/hybrid/rend-conductivity
sha256sum --quiet -c "$v/inputs.sha256"
o=$(mktemp -d)
export CARGO_PROFILE_TEST_DEBUG=0 CARGO_TARGET_DIR="$o/target"
check_rend() {
    cargo test --locked --offline --lib -- --test-threads=1 fury::rotation::hybrid::horizon::slayer::dynamic::rend_sharing::
}
check_rend | grep '^test fury::' | diff -u "$v/after.txt" -
mkdir "$o/retail-formulas" "$o/fury-poc"
tar --exclude=target -cf - . | tar -xf - -C "$o/retail-formulas"
cp ../fury-poc/hero.simc "$o/fury-poc/"
(
    cd "$o/retail-formulas"
    sed -i 's/if rend \&\& model.slayer.is_some() {/if rend {/' fury/rotation/hybrid/horizon/solve.rs
    check_rend > "$o/before" || test "$?" -eq 101
)
grep -E '^(orc false|test fury::)' "$o/before" | diff -u "$v/before.txt" -
```
