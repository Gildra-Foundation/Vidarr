use retail_formulas::market_level::{LevelError, LevelInput, LevelTables};
use retail_formulas::market_weapon::WeaponTables;
use std::collections::BTreeMap;
use std::io::{self, BufRead};
use std::time::Instant;

fn main() {
    let start = Instant::now();
    let mut args = std::env::args().skip(1);
    let mut load = || std::fs::read_to_string(args.next().unwrap()).unwrap();
    let db = LevelTables::parse(&load()).expect("invalid level cache");
    let weapons = WeaponTables::parse(&load()).expect("invalid weapon cache");
    let ready = Instant::now();
    let mut counts = BTreeMap::new();
    let mut mismatch = 0;
    let mut bonuses = Vec::with_capacity(64);
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let mut fields = line.split_whitespace();
        let _name = fields.next().unwrap();
        let _key = fields.next().unwrap();
        let status = fields.next().unwrap();
        let expected: u32 = fields.next().unwrap().parse().unwrap();
        let required: i32 = fields.next().unwrap().parse().unwrap();
        let quality: i32 = fields.next().unwrap().parse().unwrap();
        let expected_template: [u32; 3] =
            std::array::from_fn(|_| fields.next().unwrap().parse().unwrap());
        let armor: i64 = fields.next().unwrap().parse().unwrap();
        let reference: [Option<f64>; 5] = std::array::from_fn(|_| match fields.next().unwrap() {
            "-" => None,
            v => Some(v.parse().unwrap()),
        });
        let mut nums = fields.map(|s| s.parse::<i32>().unwrap());
        let item = nums.next().unwrap();
        let drop_level = nums.next().unwrap();
        let tuning = nums.next().unwrap();
        let crafted_or_redirected = nums.next().unwrap() == 1;
        bonuses.clear();
        bonuses.extend(nums);
        let actual = db.budget(
            &weapons,
            LevelInput {
                item,
                player_level: 90,
                drop_level,
                tuning,
                crafted_or_redirected,
                bonuses: &bonuses,
            },
        );
        let result = match actual {
            Ok(b)
                if status == "native_resolved"
                    && u32::from(b.scaling.level) == expected
                    && i32::from(b.scaling.quality) == quality
                    && i32::from(b.scaling.required) == required
                    && [b.class, b.subclass, b.inventory] == expected_template
                    && i64::from(b.armor) == armor =>
            {
                if b.class != 2 {
                    "item"
                } else if let Some(w) = b.weapon {
                    let values = [
                        w.min as f64,
                        w.max as f64,
                        w.speed,
                        w.tooltip_dps,
                        w.combat_dps,
                    ];
                    if reference[..4].iter().all(Option::is_some)
                        && reference
                            .iter()
                            .zip(values)
                            .all(|(r, n)| r.is_none() || *r == Some(n))
                    {
                        if reference[4].is_some() {
                            "weapon"
                        } else {
                            "tooltip_only"
                        }
                    } else if reference == [None; 5] && w.max == 0 {
                        "rounded_no_reference"
                    } else {
                        "mismatch"
                    }
                } else {
                    "mismatch"
                }
            }
            Err(LevelError::OutOfRange(n)) if status == "invalid_level" && n as u32 == expected => {
                "invalid_level"
            }
            Err(LevelError::UnknownTuning) if status == "native_error" => "unverified_tuning",
            _ => "mismatch",
        };
        if result == "mismatch" {
            mismatch += 1;
            println!("{line} {actual:?}");
        }
        *counts.entry(result).or_insert(0usize) += 1;
    }
    eprintln!("{counts:?}");
    eprintln!(
        "load {:?} stream and compare {:?}",
        ready - start,
        ready.elapsed()
    );
    assert!(!counts.is_empty() && mismatch == 0);
}
