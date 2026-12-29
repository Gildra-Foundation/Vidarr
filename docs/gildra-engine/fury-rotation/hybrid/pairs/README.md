# Перечисление вариантов двух независимых слотов

В [общем модуле Rust](../../../../../standalone/retail-formulas/selection/pairs.rs) итератор `disjoint` выдаёт по одному результату на каждую сумму характеристик. Вместе с минимальной ценой выдаются идентификаторы лотов в исходном порядке слотов и число подходящих пар. При равной цене выбираем лексикографически меньшие идентификаторы. Суммы двух значений `u32` вычисляются в `u64`. До сложения цен проверяем остаток бюджета.

Сортируем по вектору характеристик более длинный список. Добавление фиксированного вектора сохраняет порядок. Для каждого элемента короткого списка храним в куче не более одной подходящей пары. Одинаковые суммы идут подряд. Дополнительная память ограничена числом входных лотов, время в худшем случае всё ещё зависит от произведения размеров списков.

Условие применимости — лоты двух слотов заранее проверены и не конкурируют за остаток, а равные суммы характеристик взаимозаменяемы при всех дальнейших решениях. Кольца, ограничения уникальности и эффекты предметов требуют отдельных правил. В [примере Fury](../../../../../standalone/retail-formulas/examples/fury_static_screen.rs) остаётся массив всех уникальных вариантов для прежней нумерации по цене и лотам. Ограничение памяти относится к генератору. Полный поиск на 16 слотах здесь не измерен.

## Измерения

[Синтетический контроль](benchmark.rs) проверяет каждую сумму, цену, порядок и оба идентификатора на независимых осях. У всех предметов цена 1 при бюджете 2. Сравнение с прежним алгоритмом на `BTreeMap` включает построение входов и обход результата без хранения итогового массива. Числа в таблице — медианы времени и суммы пользовательского и системного времени CPU, максимум VmHWM по трём отдельным процессам. В [исходных измерениях](runs.csv) указано также значение RSS из Linux wait4, которое может захватывать память Python до exec.

| Пар | Алгоритм | Время, мс | CPU, мс | Пик VmHWM, КиБ |
|---:|---|---:|---:|---:|
| 65 536 | BTreeMap | 22,4 | 19,3 | 7 976 |
| 65 536 | Итератор | 8,0 | 7,8 | 992 |
| 1 048 576 | BTreeMap | 261,5 | 258,4 | 99 852 |
| 1 048 576 | Итератор | 99,1 | 98,0 | 2 236 |

Сравнение на Элкардии охватывает подготовленные файлы [ЕС 1403](../static-screen/market.tsv) и [США 3676](../static-screen/us-3676/market.tsv), голову и нагрудник. При бюджете 10 млн медных монет 10 537 и 1 555 пар дали 3 579 и 465 разных сумм. В обоих случаях вывод всех приоритетов и [проверки пятёрки вместе с надетым](../gear-selection/pairs/) совпал побайтно с сохранёнными результатами Rust. Время этих однократных запусков при фоновой компиляции приведено для справки. Сравнение проверяет сохранность результатов модели, точность DPS относительно внешнего эталона не оценивалась.

## Повторение

База `62f29e85` с изменениями `selection.rs`, `selection/pairs.rs` и `examples/fury_static_screen.rs` этой задачи. Linux x86_64, Intel Xeon D-1520, Rust 1.100.1, Python 3.11.2. Команды из `standalone/retail-formulas`. [Два модульных теста](tests.txt) покрывают 512 рынков с повторным обходом в обратном порядке и границы целых чисел. Три проверки примера охватывают лоты, бюджеты и параллельный отбор.

```sh
d=../../docs/gildra-engine/fury-rotation/hybrid
tmp=$(mktemp -d)
cargo test --locked --offline --release --lib selection::pairs:: -- --test-threads=1
cargo test --locked --offline --release --example fury_static_screen -- --test-threads=1
cargo build --locked --offline --release --example fury_static_screen
rustc --edition 2021 -O "$d/pairs/benchmark.rs" -o "$tmp/bench"
python3 -B - "$d" "$tmp/bench" "${CARGO_TARGET_DIR:-target}/release/examples/fury_static_screen" <<'PY'
from measure_hybrid_scaling import measure
from pathlib import Path
from hashlib import sha256
import sys
d, bench, screen = map(lambda arg: Path(arg).resolve(), sys.argv[1:])
print("mode,n_or_realm,repetition,groups,vmhwm_kib,wall_s,user_s,sys_s,wait4_rss_kib,sha256")
for n in (256, 1024):
    for run in range(3):
        for name in (("map", "stream") if run % 2 == 0 else ("stream", "map")):
            data, usage = measure([bench, name, str(n)])
            print(name, n, run + 1, data.decode().strip(), *usage.values(), "-", sep=",")
for realm, folder, seed in (("1403", "", "56113"), ("3676", "us-3676", "57113")):
    market = d / "static-screen" / folder
    for name in ("curve", "paired"):
        opts = [seed, "4096", "32"] if name == "paired" else []
        check = market / "curve.tsv" if name == "curve" else d / "gear-selection/pairs" / f"{realm}-paired-1.tsv"
        data, usage = measure([screen, name, market / "market.tsv", "10000000", "8", *opts])
        assert data == check.read_bytes()
        print(name, realm, 1, int(data.splitlines()[0].split()[-1]), "-", *usage.values(), sha256(data).hexdigest(), sep=",")
PY
```

## Проверка размера кучи

[Первая серия на dc198fd4](mutations.csv) обнаружила 8 из 9 скомпилированных мутаций. Замена `left.len() > right.len()` на `false` сохраняла суммы и выбор лотов, но всегда строила кучу по первому списку.

Теперь проверяем фактическое число элементов в начальной куче. Готовим 3 лота с ценами 1, 2 и 3 и ещё 4 096 лотов с ценой 1 в другом слоте. При бюджетах от 0 до 4 ожидаем соответственно 0, 0, 1, 2 и 3 элемента в обоих порядках входных списков. При бюджете 2 мутация в обратном порядке создаёт 4 096 элементов вместо одного. При дальнейшем обходе каждый элемент кучи только заменяется или удаляется. Тест контролирует число элементов, измерения RSS выше относятся к первой версии.

[Чистая сборка](heap-tests.txt) прошла 3 теста. [Повторная серия](after.csv) обнаружила все 9 мутаций. Команды из `standalone/retail-formulas` на том же Rust 1.100.1.

```sh
d=../../docs/gildra-engine/fury-rotation/hybrid
tmp=$(mktemp -d)
rustc --edition 2021 --test selection/pairs.rs -o "$tmp/pairs"
"$tmp/pairs" --test-threads=1
python3 -B - "$d/pairs/mutations.csv" "$d/pairs/after.csv" <<'PY'
import csv, subprocess, sys, tempfile
from pathlib import Path
src = Path("selection/pairs.rs").read_text()
before, after = [list(csv.DictReader(open(path))) for path in sys.argv[1:]]
def changes(rows):
    return [(row["before"], row["after"]) for row in rows]
assert len(before) == 9 and changes(before) == changes(after)
with tempfile.TemporaryDirectory() as work:
    for row in after:
        old, new = row["before"], row["after"]
        assert src.count(old) == 1
        Path(work, "test.rs").write_text(src.replace(old, new))
        subprocess.run(["rustc", "--edition=2021", "--test", "test.rs"], cwd=work, check=True)
        p = subprocess.run(["./test", "--test-threads=1"], cwd=work, stdout=subprocess.PIPE, text=True, timeout=30)
        failed = [l.split()[1] for l in p.stdout.splitlines() if l.startswith("test tests::") and l.endswith(" FAILED")]
        assert p.returncode == 101 and failed
        assert (p.returncode, " ".join(failed)) == (int(row["exit"]), row["failed"])
        print(old, p.returncode, *failed)
PY
```
