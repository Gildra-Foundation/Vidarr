//! Read static item totals only. See marks_weapons.py for cache provenance.
#[path = "support/marks_sources.rs"]
mod damage;
use damage::Sources;
use retail_combat::{Encounter, Phase};
use retail_formulas::{
    marks::{batch, Accessories, ArmorEffects, Plan, Race},
    mid2::VenomSources,
    ratings::Ratings,
};
use std::io::{self, BufRead};
#[derive(Default)]
struct Breakdown(Sources, [f64; 2]);
impl retail_combat::Sink for Breakdown {
    fn record(&mut self, now: u64, event: retail_combat::Event) {
        match event.spell {
            1306604 => self.1[0] += event.amount,
            1305374 => self.1[1] += event.amount,
            _ => self.0.record(now, event),
        }
    }
}

fn main() -> Result<(), String> {
    let mut args = std::env::args().skip(1);
    let code = args.next().ok_or("missing build")?;
    let runes = args.next().ok_or("missing runes")?;
    let Some(retail_formulas::roster::Build::Sentinel(build)) = retail_formulas::roster::get(254)
        .map_err(|_| "missing spec")?
        .prepare(&format!("talents={code}\nomnium_talents={runes}"))
    else {
        return Err("invalid build".into());
    };
    let n = args
        .next()
        .and_then(|x| x.parse::<u64>().ok())
        .filter(|&n| n >= 2)
        .ok_or("invalid count")?;
    let seed = args
        .next()
        .and_then(|x| x.parse::<u64>().ok())
        .ok_or("missing seed")?;
    let mut args = args.peekable();
    let (accessories, extra) = match args.peek().map(String::as_str) {
        Some("--guillotine") => (Accessories::Guillotine, 1),
        Some("--both") => (Accessories::Both, 2),
        _ => (Accessories::None, 0),
    };
    if extra > 0 {
        args.next();
    }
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
            accessories,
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
            (0, 0)
                if extra == 0
                    && mail == 0
                    && enchant == 0
                    && [ring1, ring2, colors, linings] == [0; 4] =>
            {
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
            let mut out = Breakdown::default();
            let mut trinkets = [0u64; 4];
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
                let (blade, heart, time, stack) = actor.accessory_counts(120000);
                for (sum, value) in
                    trinkets
                        .iter_mut()
                        .zip([u64::from(blade), u64::from(heart), time, stack])
                {
                    *sum += value;
                }
            }
            Ok::<_, String>((
                applications,
                uptime,
                grants,
                duration,
                triggers,
                active,
                trinkets,
                out,
            ))
        })?;
        for (a, t, g, d, h, u, trinkets, out) in rows {
            print!("{} {}", a as f64 / n as f64, t as f64 / (1200. * n as f64));
            print!(" {} {}", g as f64 / n as f64, d as f64 / (1200. * n as f64));
            print!(" {} {}", h as f64 / n as f64, u as f64 / (1200. * n as f64));
            if extra > 0 {
                for (i, v) in trinkets.iter().enumerate() {
                    print!(" {}", *v as f64 / n as f64 / if i < 2 { 1. } else { 1200. });
                }
            }
            for x in out.0 .0.iter().chain(&out.1[..extra]) {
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
