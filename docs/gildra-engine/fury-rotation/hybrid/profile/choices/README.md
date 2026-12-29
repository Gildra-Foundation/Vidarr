# Контрольные замены талантов Элкардии

Исходный экспорт `../fury-poc/hero.simc`, формат 2, специализация 72, уровень 81. В каждой сборке сохранены экипировка, ветка Mountain Thane, все выбранные узлы и ранги. Смещения даны от начала значения `talents` с нуля.

| Файл | Узел | Запись и ранг до → после | Смещение и символ |
| --- | --- | --- | --- |
| build1.simc | 90398 | Powerful Enrage 119112 (1) → Frenzied Enrage 112267 (1) | 55, `2` → `W` |
| build2.simc | 94792 | Thorim’s Might 118834 (1) → Gathering Clouds 117389 (1) | 70, `N` → `F` |
| build3.simc | Оба | Обе замены | 55 и 70 |

Генератор проверил все три строки через `decode_pinned` с оригинальным экспортом, сверил точные замены во всём списке назначений и проверил допуск всех 70 активных записей деревьев 1–3 через `check_variable_thane_talents`. Повторная генерация совпала с файлами побайтно. Эти три варианта одного персонажа зависимы. Проверка не оценивает DPS, легальность исходной сборки в клиенте и переносимость на других игроков.

## Повторение из `standalone/retail-formulas`

Rust и Cargo 1.100.1. Контрольные суммы исходного и полученных профилей находятся в [inputs.sha256](inputs.sha256).

```sh
set -eu
d=../../docs/gildra-engine/fury-rotation/hybrid/profile/choices
sha256sum -c "$d/inputs.sha256"
out=$(mktemp -d)
cargo build --locked --offline --lib --target-dir "$out/target"
rustc --edition 2021 --extern retail_formulas="$out/target/debug/libretail_formulas.rlib" "$d/choices.rs" -o "$out/choices"
"$out/choices" "$out"
for i in 1 2 3
do
    cmp "$out/build$i.simc" "$d/build$i.simc"
done
```
