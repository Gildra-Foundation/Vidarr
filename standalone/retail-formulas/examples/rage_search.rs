//! Human level 90, weapon-only tests/rage.simc, total secondary ratings before racial modifiers.
use retail_combat::{batch, trials::estimate, Encounter, Phase};
use retail_formulas::fury::controlled::{
    rage::{RagePlan, Weapon},
    CombatStats,
};
use std::io::{self, BufRead};

fn prepare(
    row: &[f64; 12],
    entries: &[(u32, u8)],
    execute: bool,
    native: bool,
) -> Result<RagePlan, retail_formulas::Error> {
    let [crit, haste, mastery, vers, mstr, mdps, ms, mavg, ostr, odps, os, oavg] = *row;
    if row.iter().any(|x| !x.is_finite() || *x < 0.)
        || row[..4].iter().any(|x| x.fract() != 0.)
        || [ms, os].iter().any(|x| x.fract() != 0.)
    {
        return Err(retail_formulas::Error::Stats);
    }
    let ap = 620. + mstr + ostr;
    let stats = CombatStats {
        main_ap: ap + (6. * mdps).floor(),
        off_ap: ap + (6. * odps).floor(),
        ..CombatStats::probe()
    }
    .human_ratings([crit, haste, mastery, vers])?;
    let build = if native {
        RagePlan::default_control
    } else if execute {
        RagePlan::execute_control
    } else {
        RagePlan::with_talents
    };
    build(
        stats,
        ap,
        [
            Weapon {
                speed_ms: ms as u64,
                average: mavg,
            },
            Weapon {
                speed_ms: os as u64,
                average: oavg,
            },
        ],
        entries,
    )
}
fn main() {
    let mut args = std::env::args().skip(1);
    let workers = args.next().unwrap().parse().unwrap();
    let trials = args.next().unwrap().parse().unwrap();
    let seed = args.next().unwrap().parse().unwrap();
    let mut args = args.peekable();
    let native = args.next_if(|arg| arg == "--native").is_some();
    let seconds: u64 = if native {
        args.next().unwrap().parse().unwrap()
    } else {
        210
    };
    assert!((1..=3600).contains(&seconds));
    let execute = args.next_if(|arg| arg == "--execute").is_some();
    let entries: Vec<_> = args.map(|id| (id.parse().unwrap(), 1u8)).collect();
    let fight = Encounter::new(vec![Phase {
        duration: seconds * 1000,
        enemies: vec![1],
        moving: false,
        in_melee: true,
    }])
    .unwrap();
    let rows: Vec<[f64; 12]> = io::stdin()
        .lock()
        .lines()
        .map(|line| {
            line.unwrap()
                .split_whitespace()
                .map(|s| s.parse().unwrap())
                .collect::<Vec<_>>()
                .try_into()
                .unwrap()
        })
        .collect();
    let scores = batch::evaluate(&rows, workers, |row| {
        let plan = prepare(row, &entries, execute, native)
            .map_err(|_| retail_combat::Error::Unsupported)?;
        estimate(trials, |trial| fight.dps(&mut plan.start(seed, trial)))
    })
    .unwrap();
    for s in scores {
        println!("{:.9} {:.9} {}", s.mean, s.se, s.count);
    }
}
