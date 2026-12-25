use retail_formulas::market_weapon::WeaponTemplate;
use std::io::{self, BufRead};

fn main() {
    let mut count = 0;
    let mut errors = 0;
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let mut words = line.split_whitespace();
        let name = words.next().unwrap();
        let key = words.next().unwrap();
        let id = words.next().unwrap();
        let mut read = || words.next().unwrap().parse::<u32>().unwrap();
        let template = WeaponTemplate {
            inventory: read(),
            subclass: read(),
            flags_2: read(),
            delay_ms: read(),
            spread: words.next().unwrap().parse().unwrap(),
        };
        let budgets = std::array::from_fn(|_| words.next().unwrap().parse().unwrap());
        let actual = template.damage(budgets);
        let expected: [f64; 4] = std::array::from_fn(|_| words.next().unwrap().parse().unwrap());
        assert!(words.next().is_none());
        count += 1;
        if actual.map(|w| [f64::from(w.min), f64::from(w.max), w.speed, w.tooltip_dps])
            != Some(expected)
        {
            errors += 1;
            println!("{name} {key} {id} {actual:?} {expected:?}");
        }
    }
    assert!(count > 0);
    eprintln!("rows={count} mismatches={errors}");
    if errors != 0 {
        std::process::exit(1);
    }
}
