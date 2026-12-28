# Контроль прежнего решателя Mountain Thane

Здесь сохранены независимые прогнозы [при 100%](snap-100.csv) и [при 15%](snap-15.csv) здоровья цели. Цель проверки — установить, сохранились ли результаты при сокращении графа переходов и изменении метода ускорения сходимости. Взяты те же 12 сочетаний, что в [основном отчёте](../README.md). Для каждого профиля проверены пустой узел 94797 и оба варианта выбора при активных талантах Recklessness, Avatar и Reckless Abandon.

В отдельной копии `7ce92a57` единственное изменение — временный предел `MAX_LINKS` с 16 777 216 до 50 331 648. Старый решатель превышал обычный предел в 8 из 12 случаев, максимальное число связей на расчёт составило 22 248 370. Новый решатель укладывается в обычный предел с максимумом 6 636 528. Увеличение предела относится только к сохранённому контролю.

## Итоги сравнения

| Серия | 100% HP, с | 15% HP, с | Всего, с | Пик RSS, КиБ | Сумма состояний | Сумма связей | Макс. невязка |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Прежний решатель](measurements.csv) | 169,199094 | 222,536429 | 391,735523 | 484 100 | 1 902 041 | 206 488 094 | 2,0359 × 10⁻¹² |
| [Граф достижимых состояний](../reach/measurements.csv) | 116,515628 | 131,743257 | 248,258885 | 257 160 | 1 742 905 | 75 332 481 | 1,5345 × 10⁻¹² |
| [После ускорения сходимости](../measurements.csv) | 80,354008 | 121,689796 | 202,043804 | 257 436 | 1 742 905 | 75 332 481 | 1,7860 × 10⁻¹² |

Итоговый вариант ускорил эти расчёты в **1,94 раза**. Пик RSS снизился на 46,82%, суммарное число состояний на 8,37%, связей на 63,52%. Для каждой серии сложено время двух процессов Rust и взят максимальный из двух пиков RSS. Каждый процесс выдаёт шесть строк. Время внешней проверки исключено. Замеры единичные, на них влияет нагрузка машины. Ускорение относится к указанным профилям и условиям боя.

При попарной сверке всех трёх серий общий DPS совпал во всех строках до шестого знака. Из 522 числовых значений между старым решателем и каждой новой версией отличается только вклад Crushing Blow у low со Snap Induction при 100% здоровья цели. Он вырос с 685,932313786 до 685,932313787 DPS. Две новые версии совпали по всем 522 значениям.

[Скрипт сравнения](../../../../../standalone/retail-formulas/compare_fury_snap.py) проверяет состав полей, профили, флаги, балансы, порядок замеров и SHA-256 файлов. Для общего DPS и остальных полей с шестью знаками допустима разница 0,000001, для остальных чисел — единица восьмого или девятого знака согласно формату Rust. Величина допуска не зависит от того, как записано конкретное число в CSV. Размеры графа показаны отдельно. Невязка должна быть от 0 до 10⁻¹⁰ в каждой строке. Хеши позволяют сверить файлы с манифестом, но не подтверждают время их создания.

Из корня репозитория можно повторить проверку сохранённых файлов без запуска движка и SimC.

```bash
series=docs/gildra-engine/fury-rotation/snap
python3 -B standalone/retail-formulas/compare_fury_snap.py \
    "$series/legacy" "$series/reach" "$series"
```

Второй каталог содержит полную серию с независимой проверкой. Третий можно опустить или передать в нём только два прогноза и манифест. Скрипт проверяет внешние отчёты отдельно от сравнения прогнозов.

## Повторение прежнего расчёта

Команды выполняются в Bash из корня репозитория на Linux. В сохранённом замере использованы Rust и Cargo 1.100.1, Python 3.11.2. Нужны эти инструменты в PATH и локальная история с коммитом `7ce92a57`. Сборка и результаты остаются в отдельном временном каталоге. Процессы получают лимит адресного пространства 2024 МиБ. Сборка в замер не входит.

```bash
set -euo pipefail
tmp=$(mktemp -d)
git archive 7ce92a57 standalone/retail-formulas | tar -x -C "$tmp"
export CARGO_TARGET_DIR="$tmp/target" CARGO_NET_OFFLINE=true
export RAYON_NUM_THREADS=1 OMP_NUM_THREADS=1 RUST_TEST_THREADS=1
(
    cd "$tmp/standalone/retail-formulas"
    python3 -B - <<'PY'
from pathlib import Path
p = Path("markov/rates.rs")
old = b"pub(super) const MAX_LINKS: usize = 16_777_216;"
data = p.read_bytes()
assert data.count(old) == 1
p.write_bytes(data.replace(old, old.replace(b"16_777_216", b"50_331_648")))
PY
    nice -n 19 cargo build -j1 --locked --offline --release --example fury_rotation
    nice -n 19 python3 -B - "$tmp" <<'PY'
import csv
from pathlib import Path
import resource
import sys
import measure_fury_cooldowns as study

root = Path(sys.argv[1])
binary = root / "target/release/examples/fury_rotation"
folder = root / "legacy"
folder.mkdir()
cap = 2024 * 1024**2
resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
with (folder / "measurements.csv").open("x", newline="") as out:
    table = csv.DictWriter(out, ["file", "seconds", "max_rss_kib", "sha256"], lineterminator="\n")
    table.writeheader()
    for hp, flags in [(100, []), (15, ["--execute"])]:
        row = study.measure([binary, "5", "--snap", *flags], folder / f"snap-{hp}.csv")
        assert row["max_rss_kib"] < 2 * 1024**2
        table.writerow(row)
PY
)
series=docs/gildra-engine/fury-rotation/snap
python3 -B standalone/retail-formulas/compare_fury_snap.py \
    "$tmp/legacy" "$series/reach" "$series"
```
