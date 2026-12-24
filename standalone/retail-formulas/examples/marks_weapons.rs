//! Read static item totals only. See marks_weapons.py for cache provenance.
#[path = "support/marks_sources.rs"]
mod damage;
use damage::Sources;
use retail_combat::{Encounter, Phase};
use retail_formulas::{
    marks::{batch, ArmorEffects, Plan, Race, Sentinel},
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
        let [sources, necklace, mail, ring1, ring2, colors, linings, enchant, weapon, agi, c, h, m, v, ref items @ ..] =
            row[..]
        else {
            return Err("invalid equipment".into());
        };
        let ratings = Ratings::secondary([c, h, m, v].map(f64::from));
        let armor = ArmorEffects {
            full_mail: match mail {
                0 => false,
                1 => true,
                _ => return Err("invalid mail flag".into()),
            },
            weapon_enchant: (enchant != 0).then_some(enchant),
            rings: [ring1, ring2].map(|x| (x != 0).then_some(x)),
            diamond_colors: colors.try_into().map_err(|_| "invalid diamond")?,
            linings_331: linings.try_into().map_err(|_| "invalid lining count")?,
        };
        let plan = match (sources, necklace) {
            (0, 0) if mail == 0 && enchant == 0 && [ring1, ring2, colors, linings] == [0; 4] => {
                Plan::sentinel_bow_for(agi, weapon, ratings, 40., build, Race::Dwarf)
            }
            (0..=2, 0..=1) => Plan::equipped_bow(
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
                armor,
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
            let (mut grants, mut duration) = (0u64, 0u64);
            let (mut triggers, mut active) = (0u64, 0u64);
            for trial in 0..n {
                let mut actor = plan.start(7).with_channel_lag(seed, trial);
                fight
                    .run(&mut actor, &mut out)
                    .map_err(|e| format!("trial {trial}: {e:?}"))?;
                let (a, t) = actor.venom_counts(120000);
                applications += u64::from(a);
                uptime += t;
                let (g, d) = actor.lining_counts(120000);
                grants += u64::from(g);
                duration += d;
                let (h, u) = actor.mastery_counts(120000);
                triggers += u64::from(h);
                active += u;
            }
            Ok::<_, String>((
                applications,
                uptime,
                grants,
                duration,
                triggers,
                active,
                out,
            ))
        })?;
        for (a, t, g, d, h, u, out) in rows {
            print!("{} {}", a as f64 / n as f64, t as f64 / (1200. * n as f64));
            print!(" {} {}", g as f64 / n as f64, d as f64 / (1200. * n as f64));
            print!(" {} {}", h as f64 / n as f64, u as f64 / (1200. * n as f64));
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
