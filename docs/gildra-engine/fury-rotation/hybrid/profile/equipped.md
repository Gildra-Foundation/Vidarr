# Общий источник характеристик Элкардии

Перенёс 16 строк M70 (18428cd) и параметры обеих рук в `fury/elkardia.rs`. Примеры Rust и проверка аукциона читают одни данные. Порядок в этом источнике отличается от `stock::Profile`, поэтому при импорте нужно сопоставлять имена слотов.

Проверка из `standalone/retail-formulas` на rustc 1.100.1

```sh
sha256sum -c ../../docs/gildra-engine/fury-rotation/hybrid/profile/inputs.sha256
cargo test --locked --offline --test fury_elkardia
python3 -B -m unittest -v test_extract_fury_static
python3 -B -c 'from extract_fury_static import equipped;print(equipped("head"),equipped("chest"))'
```

Две проверки Rust и три Python прошли. Сила 277, броня 404, рейтинги 327 / 208 / 236 / 31. Вывод извлечения двух надетых вещей

```text
('head', 0, 154029, 0, 1, 22, 50, 21, 23, 0, 0) ('chest', 0, 154026, 0, 1, 22, 66, 23, 21, 0, 0)
```

Эффекты вещей и корректность иных вариантов уровней этим переносом не проверялись.
