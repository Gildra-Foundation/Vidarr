//! Verify bare auction item projections against SimC without feeding the oracle into the formula.
use retail_formulas::{
    hybrid::{ItemAttributes, NativeConversion},
    market_stats::{ArmorInput, BareItem},
};
use std::{
    hint::black_box,
    io::{self, BufRead},
    time::{Duration, Instant},
};

fn main() {
    let mut line = String::new();
    let mut stdin = io::stdin().lock();
    let mut spec = 0;
    let mut conversion = None;
    let mut batch = Vec::with_capacity(4096);
    let mut elapsed = Duration::ZERO;
    let mut rows = 0;
    let mut errors = 0;
    let mut measure = |items: &[BareItem], actor: NativeConversion| {
        let start = Instant::now();
        for _ in 0..32 {
            for item in black_box(items) {
                black_box(item.applied(actor));
            }
        }
        elapsed += start.elapsed();
    };
    loop {
        line.clear();
        if stdin.read_line(&mut line).unwrap() == 0 {
            break;
        }
        let mut fields = line.split_whitespace();
        let id = fields.next().unwrap().parse::<u16>().unwrap();
        let name = fields.next().unwrap();
        let key = fields.next().unwrap();
        if id != spec || batch.len() == 4096 {
            if let Some(actor) = conversion {
                measure(&batch, actor);
                batch.clear();
            }
            conversion = NativeConversion::for_spec(id);
            spec = id;
        }
        let mut read = || fields.next().unwrap().parse::<u32>().unwrap();
        let item = BareItem {
            armor: ArmorInput {
                level: read(),
                quality: read(),
                class: read(),
                subclass: read(),
                inventory: read(),
            },
            socket: read(),
            primary: ItemAttributes {
                fixed: std::array::from_fn(|_| read()),
                hybrid: std::array::from_fn(|_| read()),
            },
            stamina: read(),
            ratings: std::array::from_fn(|_| read()),
            bonus_armor: read(),
            legacy: std::array::from_fn(|_| read()),
        };
        let actual = item.applied(conversion.expect("unknown actor"));
        let oracle: [u32; 46] = std::array::from_fn(|_| read());
        assert!(fields.next().is_none());
        if actual != Some(oracle) {
            errors += 1;
            match actual {
                None => println!("{name} {key} unsupported"),
                Some(values) => {
                    for (i, (&a, b)) in values.iter().zip(oracle).enumerate() {
                        if a != b {
                            println!("{name} {key} {i} {a} {b}");
                        }
                    }
                }
            }
        }
        rows += 1;
        batch.push(item);
    }
    measure(&batch, conversion.expect("no data"));
    eprintln!(
        "rows={rows} mismatches={errors} mean_us={:.2}",
        elapsed.as_secs_f64() * 1e6 / 32.
    );
    if errors != 0 {
        std::process::exit(1);
    }
}
