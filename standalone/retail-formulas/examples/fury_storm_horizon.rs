//! PAIR DURATION_US BINS WORKERS exact LIMIT
//! PAIR DURATION_US BINS WORKERS sample|phases SEED GROUPS
//! PAIR is odyn, massacre or fresh. Variant zero removes that one entry from
//! Elkardia. Variant one uses all 70 entries. No equipment effects.
#[path = "support/elkardia.rs"]
mod elkardia;
use elkardia::{control, GEAR, MAIN, OFF};
use retail_formulas::{
    armor::Armor,
    fury::{
        analytical::Failure,
        rotation::{
            hybrid::{Budget, Candidate, Estimate, Horizon, Storm},
            Grid, Resolution,
        },
    },
    markov,
};

const HEADER: &str = concat!(
    "pair,duration_us,bins,mode,seed,groups,limit,variant,entries,status,dps,se,",
    "gain_pct,gain_se_pp,lightning_dps,odyn_dps,wounds_dps,bloodbath_dot_dps,",
    "reck_seconds,reck_casts,execute_casts,rampage_casts,odyn_casts,",
    "final_interval_damage,decisions,work"
);
const ODYN: u32 = 136735;
const MASSACRE: u32 = 112279;

// Diagnostic only. Average separate stationary estimates over the
// portions of the linear health schedule before and after Execute.
fn phases(
    candidates: &[Candidate<'_>; 2],
    omit: u32,
    seconds: f64,
    seed: u64,
    groups: usize,
    workers: usize,
) -> Vec<String> {
    let phase = |hp, seed| {
        let mut inputs = *candidates;
        for c in &mut inputs {
            c.target.health_pct = hp;
        }
        let models = Storm::prepare_many(&inputs, workers).unwrap();
        let budget = Budget {
            seed,
            batches: groups,
            warmup: 8,
            cycles: 64,
        };
        Storm::compare(&models, budget, workers).unwrap().0
    };
    // The odd SplitMix64 increment makes this a half-cycle jump.
    let high = phase(100., seed);
    let low = phase(15., seed ^ (1 << 63));
    let mut baseline = None;
    (0..2)
        .map(|i| {
            let a = high[i];
            let b = low[i];
            let w = if i == 0 && omit == MASSACRE {
                0.2
            } else {
                0.35
            };
            let mean = |f: fn(Estimate) -> f64| (1. - w) * f(a) + w * f(b);
            let dps = mean(|r| r.dps);
            let se = ((1. - w) * a.standard_error).hypot(w * b.standard_error);
            let gain = 100. * (dps / *baseline.get_or_insert(dps) - 1.);
            // The stationary outputs do not include cross-build covariance
            // for the weighted contrast or a terminal interval.
            let gain_se = if i == 0 { "0" } else { "" };
            let data = [
                mean(|r| r.lightning_dps),
                mean(|r| r.odyn_dps + r.odyn_dot_dps),
                mean(|r| r.wounds_dps),
                mean(|r| r.bloodbath_dot_dps),
                seconds * mean(|r| r.recklessness_uptime),
                seconds * mean(|r| r.recklessness_per_second),
                seconds * mean(|r| r.execute_per_second),
                seconds * mean(|r| r.rampage_per_second),
                seconds * mean(|r| r.odyn_per_second),
            ]
            .map(|x| x.to_string())
            .join(",");
            format!(
                "ok,{dps},{se},{gain},{gain_se},{data},,,{}",
                a.steps + b.steps
            )
        })
        .collect()
}

fn main() {
    let mut args = std::env::args().skip(1);
    let pair = args.next().unwrap();
    let omit = match pair.as_str() {
        "odyn" => ODYN,
        "massacre" => MASSACRE,
        "fresh" => 112268,
        _ => panic!("expected odyn, massacre or fresh"),
    };
    let duration_us: u64 = args.next().unwrap().parse().unwrap();
    let bins: u8 = args.next().unwrap().parse().unwrap();
    let workers: usize = args.next().unwrap().parse().unwrap();
    let mode = args.next().unwrap();
    assert!(duration_us > 0 && duration_us <= u64::MAX / 3 && bins >= 2 && workers > 0);
    let (seed, groups, limit) = match mode.as_str() {
        "sample" | "phases" => {
            let seed = args.next().unwrap().parse().unwrap();
            let groups = args.next().unwrap().parse().unwrap();
            assert!((2..=1 << 31).contains(&groups));
            (seed, groups, 0)
        }
        "exact" => {
            let limit = args.next().unwrap().parse().unwrap();
            assert!(limit > 0);
            (0, 0, limit)
        }
        _ => panic!("expected sample, phases or exact"),
    };
    assert!(args.next().is_none());
    let selected = elkardia::entries(
        true,
        &[112281, 119139, 134032, 137004, 137003, 137002, 136451, ODYN],
    );
    assert_eq!(selected.len(), 70);
    assert!(selected.contains(&(MASSACRE, 1)) && selected.contains(&(ODYN, 1)));
    // The two fixed phases assume no additional 35% Bloodthirst modifier.
    assert!(!selected.iter().any(|&(id, _)| id == 136448));
    let builds = [control(&selected, omit), control(&selected, 0)];
    let candidates = builds.each_ref().map(|build| Candidate {
        build,
        race: "blood_elf",
        items: &GEAR,
        full_plate: true,
        weapons: [&MAIN, &OFF],
        target: Armor::RAID_81.into(),
        resolution: Resolution {
            rage: Grid::Exact,
            weapon_bins: bins,
        },
    });

    let rows = if mode == "phases" {
        phases(
            &candidates,
            omit,
            duration_us as f64 / 1e6,
            seed,
            groups,
            workers,
        )
    } else {
        let models = Horizon::prepare_many(&candidates, workers).unwrap();
        let (forecasts, gain) = if mode == "sample" {
            let (rows, gains) =
                Horizon::compare(&models, duration_us, seed, groups, workers).unwrap();
            (
                rows.into_iter().map(Some).collect(),
                Some((gains[0].percent, gains[0].standard_error_pp)),
            )
        } else {
            let rows: Vec<_> = models
                .iter()
                .map(|model| match model.exact(duration_us, limit) {
                    Ok(r) => Some(r),
                    Err(Failure::Chain(markov::Error::TooManyStates)) => None,
                    Err(e) => panic!("exact horizon failed: {e:?}"),
                })
                .collect();
            let gain = rows[0]
                .as_ref()
                .zip(rows[1].as_ref())
                .map(|(a, b)| (100. * (b.dps / a.dps - 1.), 0.));
            (rows, gain)
        };
        forecasts
            .into_iter()
            .enumerate()
            .map(|(i, r)| {
                let Some(r) = r else {
                    return format!("TooManyStates{}", ",".repeat(16));
                };
                let contrast = match gain {
                    None => ",".to_string(),
                    Some(_) if i == 0 => "0,0".to_string(),
                    Some((pct, se)) => format!("{pct},{se}"),
                };
                let data = [
                    r.lightning_dps,
                    r.odyn_dps,
                    r.wounds_dps,
                    r.bloodbath_dot_dps,
                    r.reck_seconds,
                    r.reck_casts,
                    r.execute_casts,
                    r.rampage_casts,
                    r.odyn_casts,
                    r.final_interval_damage,
                    r.decisions,
                ]
                .map(|x| x.to_string())
                .join(",");
                format!(
                    "ok,{},{},{contrast},{data},{}",
                    r.dps, r.standard_error, r.work
                )
            })
            .collect()
    };
    assert_eq!(rows.len(), 2);
    println!("{HEADER}");
    for (i, row) in rows.iter().enumerate() {
        let csv = format!(
            "{pair},{duration_us},{bins},{mode},{seed},{groups},{limit},{i},{},{row}",
            69 + i
        );
        assert_eq!(csv.split(',').count(), HEADER.split(',').count());
        println!("{csv}");
    }
}
