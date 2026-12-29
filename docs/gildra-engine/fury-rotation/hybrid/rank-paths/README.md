# Недостающие ранги Fury на уровне 90

[25 новых экспортов](cases.tsv) закрывают каждую нулевую ячейку в столбцах Thane и Slayer [исходного подсчёта](../path-coverage/ranks.csv). У Mountain Thane таких сочетаний ветки, записи и ранга 13, у Slayer 12. Пустая ячейка означает неприменимую ветку. Каждый пример требует точного первого ранга. В частности, первый ранг записи 137003 соответствует двум очкам узла 110412 с учётом обязательной предыдущей записи 137004.

[Генератор](generate.py) берёт класс и специализацию [MID1](../../../../../standalone/fury-poc/inputs/MID1.simc). Для Thane он переносит героическое дерево [Элкардии](../../../../../standalone/fury-poc/hero.simc), добавляет Thunder Clap и открывает цепочку Crashing Thunder → Thunder Blast → Flashing Skies или Snap Induction. Сохранены Bloodthirst, Raging Blow, Rampage и Recklessness. Все строки используют ненулевой заголовок дерева из экспорта Элкардии. Это специально составленные варианты. На отдельных путях потребовалось заменить зависимых потомков и перераспределить оставшиеся очки.

Четыре сборки отличаются только выбором в узлах 90415 и 94797.

| Строка | Узел 90415 | Узел 94797 |
|---|---|---|
| Thane-112285-1 | Avatar | Flashing Skies |
| Thane-117382-1 | Avatar | Snap Induction |
| Thane-117394-1 | Bladestorm | Flashing Skies |
| Thane-118833-1 | Bladestorm | Snap Induction |

[Проверка](check.py) подтвердила 25 разных строк, без повторов из [предыдущих 450 примеров](../graph-cases/cases.tsv). Генератор проверяет целый граф. Второй алгоритм [строит допустимый порядок покупок](../graph-cases/test_corpus.py) по тому же графу. Везде потрачены 34 очка класса, 34 специализации и 13 ветки героев. [Другой декодер](../path-coverage/audit.py) подтвердил идентификатор дерева, ветку и точный ранг каждой цели. В [отрицательных проверках](tests.txt) отклонены все 25 вариантов без Bloodthirst и 13 вариантов Thane без Thunder Clap. Проверка касается входов. Влияние талантов на DPS требует отдельного расчёта.

## Воспроизведение

Из `standalone/retail-formulas` с CPython 3.11.2. Нужен локальный `raw.jsonl` из [подготовки графа](../graph-cases/README.md) для версии 12.1.0.69587. Проверка исходника встроена в `Tree`. Остальные [контрольные суммы](inputs.sha256) проверяются отдельно.

```bash
set -eu
d=../../docs/gildra-engine/fury-rotation/hybrid/rank-paths
raw=${RAW:-../../../analytical/tree60/raw.jsonl}
out=$(mktemp -d)
sha256sum -c "$d/inputs.sha256"
{
  python3 -V
  python3 -B "$d/generate.py" "$raw" "$out/cases.tsv"
  cmp "$d/cases.tsv" "$out/cases.tsv"
  python3 -B "$d/check.py" "$raw" "$out/cases.tsv"
} > "$out/tests.txt"
diff -u "$d/tests.txt" "$out/tests.txt"
```
