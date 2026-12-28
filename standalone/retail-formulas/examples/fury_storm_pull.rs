//! PAIR DURATION_US START WORKERS exact LIMIT
//! PAIR DURATION_US START WORKERS sample SEED GROUPS
//! Compare Elkardia with and without Odyn or Massacre. Only melee-bins
//! uses the historical 48-bin clock. All other starts use hand deadlines.
#[path = "support/elkardia.rs"]
mod elkardia;
use elkardia::{control, GEAR, MAIN, OFF};
use retail_formulas::{
    armor::Armor,
    fury::{
        analytical::Failure,
        rotation::{
            hybrid::{Candidate, Horizon, Pull},
            Grid, Resolution,
        },
    },
    markov,
};

const HEADER: &str = concat!(
    "start,pair,duration_us,bins,mode,seed,groups,limit,variant,entries,status,dps,se,",
    "gain_pct,gain_se_pp,lightning_dps,odyn_dps,wounds_dps,bloodbath_dot_dps,",
    "reck_seconds,reck_casts,execute_casts,rampage_casts,odyn_casts,",
    "final_interval_damage,decisions,work"
);
const ODYN: u32 = 136735;

fn main() {
    let mut args = std::env::args().skip(1);
    let pair = args.next().unwrap();
    let omit = match pair.as_str() {
        "odyn" => ODYN,
        "massacre" => 112279,
        _ => panic!("expected odyn or massacre"),
    };
    let duration_us: u64 = args.next().unwrap().parse().unwrap();
    let start = args.next().unwrap();
    let pull = match start.as_str() {
        "melee-bins" => None,
        "melee" | "charge" | "delay" | "spread" => Some(Pull {
            charge: start != "melee",
            off_hand_us: if start == "delay" { 50_000 } else { 0 },
        }),
        _ => panic!("expected melee-bins, melee, charge, delay or spread"),
    };
    let workers: usize = args.next().unwrap().parse().unwrap();
    let mode = args.next().unwrap();
    let (seed, groups, limit) = match mode.as_str() {
        "sample" => (
            args.next().unwrap().parse().unwrap(),
            args.next().unwrap().parse().unwrap(),
            0,
        ),
        "exact" => (0, 0, args.next().unwrap().parse().unwrap()),
        _ => panic!("expected sample or exact"),
    };
    assert!(args.next().is_none() && workers > 0 && duration_us > 0);
    assert!(if mode == "exact" {
        limit > 0
    } else {
        groups >= 2
    });
    let selected = elkardia::entries(
        true,
        &[112281, 119139, 134032, 137004, 137003, 137002, 136451, ODYN],
    );
    assert_eq!(selected.len(), 70);
    assert!(selected.contains(&(omit, 1)));
    let builds = [control(&selected, omit), control(&selected, 0)];
    let bins = if pull.is_none() { 48 } else { 1 };
    let inputs = builds.each_ref().map(|build| Candidate {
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
    let models = match pull {
        Some(_) if start == "spread" => Horizon::prepare_charge(&inputs, workers),
        Some(p) => Horizon::prepare_pull(&inputs, p, workers),
        None => Horizon::prepare_many(&inputs, workers),
    }
    .unwrap();
    let (rows, gain) = if mode == "exact" {
        let rows = [0, 1].map(|i| match models[i].exact(duration_us, limit) {
            Ok(r) => Some(r),
            Err(Failure::Chain(markov::Error::TooManyStates)) => None,
            Err(e) => panic!("exact pull failed: {e:?}"),
        });
        let gain = rows[0]
            .zip(rows[1])
            .map(|(a, b)| (100. * (b.dps / a.dps - 1.), 0.));
        (rows, gain)
    } else {
        let (rows, gains) = Horizon::compare(&models, duration_us, seed, groups, workers).unwrap();
        (
            [Some(rows[0]), Some(rows[1])],
            Some((gains[0].percent, gains[0].standard_error_pp)),
        )
    };
    println!("{HEADER}");
    for (i, row) in rows.into_iter().enumerate() {
        let entries = 69 + i;
        let prefix = format!(
            "{start},{pair},{duration_us},{bins},{mode},{seed},{groups},{limit},{i},{entries}"
        );
        let Some(r) = row else {
            println!("{prefix},TooManyStates{}", ",".repeat(16));
            continue;
        };
        let contrast = match gain {
            None => ",".to_owned(),
            Some(_) if i == 0 => "0,0".to_owned(),
            Some((pct, se)) => format!("{pct},{se}"),
        };
        let metrics = [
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
        println!(
            "{prefix},ok,{},{},{contrast},{metrics},{}",
            r.dps, r.standard_error, r.work
        );
    }
}
