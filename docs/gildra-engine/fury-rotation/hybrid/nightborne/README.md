# Magical Affinity в расчёте Fury

База `42ba0718`, M70 12.1.0.69587, Rust 1.100.1, CPython 3.11.2, Linux x86_64. [Разбор школ](../nightborne-schools/README.md) установил два подходящих источника. Статический профиль и оба решателя принимают ночнорождённого (27) на уровнях 81 и 90. Базовая сила 190 и 618 до суммирования с предметами. В открытом типе `Precombat` добавлено поле `magical_affinity`. Прямые конструкторы без бонуса задают `false`. При подготовке профиля это значение определяется автоматически.

Коэффициент 1,01 применяется один раз к полной величине Thunder Blast и каждой Lightning Strike при подготовке таблиц. Для Flashing Skies ожидаемый вклад молний равен `(1 + p) × 1,01 × D`, где D уже включает ожидание крита без расового бонуса. Урон молнии не участвует в выборе следующего состояния. Формула точна при фиксированном состоянии и добавляет только одно умножение при подготовке подходящего удара. В решателе не добавляются состояния, выборки или отдельные поправки к DPS. Предварительная оценка без этих двух источников сохраняет прежнюю формулу.

- [17 модульных проверок](tests.txt) и [51 интеграционная](integrations.txt). В 1024 парах с одинаковой силой перебраны оба уровня, Conductivity, флаги боевого состояния, латы и стаки Berserk с меняющимися рейтингами от генератора с начальным значением 0x255665. В каждой паре сравнивались обычная и гарантированная молния, физический Thunder Clap, выдача ярости, шансы, таймеры и применение Rend.
- [Мутации](mutations.csv) проверяют другой ID и другую расу, усиление Clap, потерю одной из школ, двойной и аддитивный учёт и вмешательство в вероятность прока. Учитывается только падение теста на собранном Rust с тем же списком проверок. Восстановленная копия проходит.

Команды из `standalone/retail-formulas` на ревизии отчёта. Отдельно проверяются рыночные маски и полные профили. Стоимость подбора по рынку этими тестами не измеряется.

```bash
set -euo pipefail
export CARGO_PROFILE_TEST_DEBUG=0 CARGO_BUILD_JOBS=2
j=../../docs/gildra-engine/fury-rotation/hybrid/nightborne
o=$(mktemp -d)
sha256sum --quiet -c "$j/inputs.sha256"
cargo test --locked --offline --lib -- fury::equipped::racial:: fury::profile::independent:: fury::thunder:: | grep '^test .* ok$' | LC_ALL=C sort | diff -u "$j/tests.txt" -
cargo test --offline --locked --test fury_thunder --test fury_dominance --test fury_whirlwind --test fury_rampage --test fury_execute --test fury_auto_attacks | grep '^test .* ok$' | LC_ALL=C sort | diff -u "$j/integrations.txt" -
python3 -B "$j/mutations.py" "$o/out.csv" --suite affinity
diff -u "$j/mutations.csv" "$o/out.csv"
```
