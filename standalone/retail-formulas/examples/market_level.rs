use retail_formulas::market_level::{LevelError, LevelInput, LevelTables};
use std::collections::BTreeMap;
use std::io::{self, BufRead};
fn main() {
    let data = std::fs::read_to_string(std::env::args().nth(1).unwrap()).unwrap();
    let db = LevelTables::parse(&data).expect("invalid level cache");
    let mut counts = BTreeMap::new();
    let mut mismatch = 0;
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let mut fields = line.split_whitespace();
        let _name = fields.next().unwrap();
        let _key = fields.next().unwrap();
        let status = fields.next().unwrap();
        let expected: u32 = fields.next().unwrap().parse().unwrap();
        let mut nums = fields.map(|s| s.parse::<i32>().unwrap());
        let item = nums.next().unwrap();
        let drop_level = nums.next().unwrap();
        let tuning = nums.next().unwrap();
        let crafted_or_redirected = nums.next().unwrap() == 1;
        let bonuses = nums.collect::<Vec<_>>();
        let actual = db.level(LevelInput {
            item,
            drop_level,
            tuning,
            crafted_or_redirected,
            bonuses: &bonuses,
        });
        let result = match actual {
            Ok(n) if status == "native_resolved" && u32::from(n) == expected => "matched",
            Err(LevelError::OutOfRange(n)) if status == "invalid_level" && n as u32 == expected => {
                "invalid_level"
            }
            Err(LevelError::UnknownTuning) if status == "native_error" => "unverified_tuning",
            _ => {
                mismatch += 1;
                println!("{line} {actual:?}");
                "mismatch"
            }
        };
        *counts.entry(result).or_insert(0usize) += 1;
    }
    eprintln!("{counts:?}");
    assert!(!counts.is_empty() && mismatch == 0);
}
