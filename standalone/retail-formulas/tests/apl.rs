use retail_combat::expression::Expression;
use std::collections::HashMap;
#[test]
fn syntax_coverage() {
    let mut symbols = HashMap::new();
    let mut count = 0;
    let mut failures = 0;
    for row in include_str!("../apl.tsv").lines().skip(1) {
        let fields: Vec<_> = row.split('\t').collect();
        for option in fields[5].split(',') {
            let Some((key, value)) = option.split_once('=') else {
                continue;
            };
            let expr = match key {
                "target_if" => value
                    .strip_prefix("min:")
                    .or_else(|| value.strip_prefix("max:"))
                    .or_else(|| value.strip_prefix("first:"))
                    .unwrap_or(value),
                "if" | "condition" | "value" | "value_else" | "default" | "interrupt_if"
                | "cancel_if" | "early_chain_if" | "line_cd" | "sec" => value,
                _ => continue,
            };
            count += 1;
            if let Err(err) = Expression::compile(expr, |name| {
                let next = symbols.len();
                Some(*symbols.entry(name.to_string()).or_insert(next))
            }) {
                failures += 1;
                eprintln!("{} {} {err:?} {expr}", fields[0], fields[1]);
            }
        }
    }
    assert_eq!(failures, 0);
    assert_eq!(count, 2384);
}
