//! Level-90 Marksmanship controls in marks_batch.py.
use retail_combat::{Encounter, Phase};
use retail_formulas::{
    marks::{Plan, Sentinel},
    ratings::Ratings,
};
use std::io::{self, BufRead};

fn main() -> Result<(), String> {
    let mut args = std::env::args().skip(1);
    let build = args
        .next()
        .map(|s| Sentinel::decode(&s))
        .transpose()
        .map_err(|_| "unsupported Sentinel build")?;
    if args.next().is_some() {
        return Err("unexpected option".into());
    }
    let fight = Encounter::new(vec![Phase {
        duration: 120000,
        moving: false,
        in_melee: false,
        enemies: vec![1],
    }])
    .unwrap();
    let mut scores = Vec::new();
    for line in io::stdin().lock().lines() {
        let row: Vec<u32> = line
            .map_err(|e| e.to_string())?
            .split_whitespace()
            .map(str::parse)
            .collect::<Result<_, _>>()
            .map_err(|_| "invalid value")?;
        let [agi, sum, crit, haste, mastery, vers] = row[..] else {
            return Err("invalid row".into());
        };
        let ratings = Ratings::secondary([crit, haste, mastery, vers].map(f64::from));
        let plan = match build {
            Some(build) => Plan::sentinel_bow(agi, sum, ratings, 40., build),
            None => Plan::human_bow(agi, sum, ratings, 40.),
        }
        .map_err(|e| format!("{e:?}"))?;
        scores.push(
            fight
                .dps(&mut plan.start(7).with_auto_shot())
                .map_err(|e| format!("{e:?}"))?,
        );
    }
    for dps in scores {
        println!("{dps}");
    }
    Ok(())
}
