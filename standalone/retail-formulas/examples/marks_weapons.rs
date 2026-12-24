//! Read static item totals only. See marks_weapons.py for cache provenance.
#[path = "support/marks_sources.rs"]
mod damage;
use damage::Sources;
use retail_combat::{Encounter, Phase};
use retail_formulas::{
    marks::{batch, Plan, Race, Sentinel},
    mid2::VenomSources,
    ratings::Ratings,
};
use std::io::{self, BufRead};

fn main() -> Result<(), String> {
    let mut args = std::env::args().skip(1);
    let code = args.next().ok_or("missing build")?;
    let runes = args.next().ok_or("missing runes")?;
    let build = Sentinel::from_simc_profile(&format!("talents={code}\nomnium_talents={runes}"))
        .map_err(|_| "invalid build")?;
    let n = args
        .next()
        .and_then(|x| x.parse::<u64>().ok())
        .filter(|&n| n >= 2)
        .ok_or("invalid count")?;
    let seed = args
        .next()
        .and_then(|x| x.parse::<u64>().ok())
        .ok_or("missing seed")?;
    let diagnostics = match args.next().as_deref() {
        None => false,
        Some("--sources") => true,
        _ => return Err("unexpected option".into()),
    };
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
    let mut plans = vec![];
    for line in io::stdin().lock().lines() {
        let row: Vec<u32> = line
            .map_err(|e| e.to_string())?
            .split_whitespace()
            .map(str::parse)
            .collect::<Result<_, _>>()
            .map_err(|_| "invalid number")?;
        let [sources, necklace, weapon, agi, c, h, m, v, ref items @ ..] = row[..] else {
            return Err("invalid equipment".into());
        };
        let ratings = Ratings::secondary([c, h, m, v].map(f64::from));
        let plan = match (sources, necklace) {
            (0, 0) => Plan::sentinel_bow_for(agi, weapon, ratings, 40., build, Race::Dwarf),
            (0..=2, 0..=1) => Plan::venomcursed_344(
                agi,
                weapon,
                ratings,
                40.,
                build,
                Race::Dwarf,
                VenomSources {
                    armor_and_weapon: sources as u8,
                    necklace: necklace == 1,
                },
            ),
            _ => return Err("unsupported effect count".into()),
        };
        plans.push(
            plan.and_then(|p| p.with_mid2_set(items))
                .map_err(|e| format!("{e:?}"))?,
        );
    }
    let workers = 4.try_into().unwrap();
    if diagnostics {
        let rows = retail_combat::batch::evaluate(&plans, workers, |plan| {
            let mut out = Sources::default();
            let (mut applications, mut uptime) = (0u64, 0u64);
            for trial in 0..n {
                let mut actor = plan.start(7).with_channel_lag(seed, trial);
                fight
                    .run(&mut actor, &mut out)
                    .map_err(|e| format!("trial {trial}: {e:?}"))?;
                let (a, t) = actor.venom_counts(120000);
                applications += u64::from(a);
                uptime += t;
            }
            Ok::<_, String>((applications, uptime, out))
        })?;
        for (a, t, out) in rows {
            print!("{} {}", a as f64 / n as f64, t as f64 / (1200. * n as f64));
            for x in out.0 {
                print!(" {}", x / (120. * n as f64))
            }
            println!();
        }
    } else {
        for s in batch::score(&fight, plans, workers, n, seed).map_err(|e| format!("{e:?}"))? {
            println!("{} {} {}", s.mean, s.se, s.count);
        }
    }
    Ok(())
}
