//! Level-90 Marksmanship controls in marks_batch.py.
use retail_combat::{Encounter, Phase};
use retail_formulas::{
    marks::{batch, Plan, Sentinel},
    ratings::Ratings,
};
use std::io::{self, BufRead};

fn main() -> Result<(), String> {
    let mut args = std::env::args().skip(1);
    let code = args.next();
    let mut build = code
        .as_ref()
        .map(|s| Sentinel::decode(s))
        .transpose()
        .map_err(|_| "unsupported Sentinel build")?;
    let sampling = if build.is_some_and(Sentinel::channels) {
        let n = args
            .next()
            .and_then(|x| x.parse::<u64>().ok())
            .ok_or("missing trials")?;
        let seed = args
            .next()
            .and_then(|x| x.parse::<u64>().ok())
            .ok_or("missing seed")?;
        Some((n, seed))
    } else {
        None
    };
    if let Some(extra) = args.next() {
        let runes = extra
            .strip_prefix("omnium_talents=")
            .ok_or("unexpected option")?;
        if runes.is_empty()
            || !runes
                .bytes()
                .all(|c| c.is_ascii_digit() || matches!(c, b'/' | b':'))
        {
            return Err("invalid rune selection".into());
        }
        let talents = code.ok_or("missing build")?;
        build = Some(
            Sentinel::from_simc_profile(&format!("talents={talents}\n{extra}"))
                .map_err(|_| "unsupported rune selection")?,
        );
    }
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
    let mut plans = Vec::new();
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
        plans.push(plan);
    }
    if let Some((n, seed)) = sampling {
        let scores = batch::score(&fight, plans, 4.try_into().unwrap(), n, seed)
            .map_err(|e| format!("{e:?}"))?;
        for s in scores {
            println!("{} {} {}", s.mean, s.se, s.count);
        }
    } else {
        let scores = plans
            .iter()
            .map(|plan| fight.dps(&mut plan.start(7).with_auto_shot()))
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| format!("{e:?}"))?;
        for dps in scores {
            println!("{dps}");
        }
    }
    Ok(())
}
