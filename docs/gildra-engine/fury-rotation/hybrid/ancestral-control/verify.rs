//! Independent group counts and matched passive controls, plus a bounded
//! exact comparison at fixed hand delay. Prepared in one worker budget.
use retail_formulas::{
    fury::{
        analytical::Failure,
        equipped::ItemStats,
        priority::Branch,
        profile::Control,
        rotation::hybrid::{Candidate, Horizon, Pull, SlayerTiming},
    },
    markov,
};
fn main() {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let mode = args[0].as_str();
    let workers: usize = args[1].parse().unwrap();
    let ms: u64 = args[2].parse().unwrap();
    let groups: usize = args[3].parse().unwrap();
    let seed: u64 = args[4].parse().unwrap();
    let paired = mode == "paired";
    let duration = ms * 1000;
    println!("control,branch,race,status,ms,seed,groups,rows,dps,se,casts,seconds,base_dps,base_se,gain_pct,gain_se_pp,ratings");
    for (control, raw, cases, key) in [
        (
            Control::Elkardia,
            include_str!("../../../../../standalone/fury-poc/hero.simc"),
            include_str!("../graph-cases/cases.tsv"),
            "branch-81",
        ),
        (
            Control::Mid1,
            include_str!("../../../../../standalone/fury-poc/inputs/MID1.simc"),
            include_str!("../rank-paths/cases.tsv"),
            "Thane-112285-1",
        ),
        (
            Control::Mid2,
            include_str!("../../../../../standalone/fury-poc/inputs/MID2.simc"),
            include_str!("../rank-paths/cases.tsv"),
            "Thane-112285-1",
        ),
    ] {
        if !paired && control != Control::Elkardia {
            continue;
        }
        let talents = cases
            .lines()
            .map(|l| l.split('\t').collect::<Vec<_>>())
            .find(|f| f[0] == key && f[2] == "1")
            .unwrap()[3];
        let other = raw.replacen(
            raw.lines().find(|l| l.starts_with("talents=")).unwrap(),
            &format!("talents={talents}"),
            1,
        );
        for source in [raw, other.as_str()] {
            let actor = control.load_static(source).unwrap();
            assert_eq!(
                actor.excluded_omnium().len(),
                if control == Control::Mid2 { 5 } else { 0 }
            );
            let branch = actor.branch();
            let c = actor.candidate();
            let ratings = std::array::from_fn::<_, 4, _>(|i| {
                c.items.iter().map(|it| it.ratings[i]).sum::<f64>().round()
            });
            let ratings = ratings.map(|x| x.to_string()).join("/");
            for (race, strength, live) in
                [("dark_iron_dwarf", 2., 8.0_f64), ("maghar_orc", 3., 15.)]
            {
                let active = Candidate { race, ..c };
                let mut adjusted = c.items.to_vec();
                adjusted.push(ItemStats {
                    strength,
                    ..Default::default()
                });
                let neutral = Candidate {
                    race: "pandaren",
                    items: &adjusted,
                    ..c
                };
                let values = [neutral, active].map(|case| {
                    let s = case
                        .build
                        .precombat(case.race, case.items, case.full_plate)
                        .unwrap();
                    [
                        s.strength,
                        s.armor,
                        s.attack_power,
                        s.crit,
                        s.attack_haste,
                        s.mastery,
                        s.mastery_points,
                        s.damage_versatility,
                    ]
                });
                assert_eq!(values[0], values[1]);
                let pull = Pull {
                    charge: true,
                    off_hand_us: 50_000,
                };
                let mut models = match (branch, paired) {
                    (Branch::Thane, true) => {
                        Horizon::prepare_thane_variable_charge(&[neutral, active, active], workers)
                    }
                    (Branch::Slayer, true) => {
                        Horizon::prepare_slayer_variable_charge(&[neutral, active, active], workers)
                    }
                    (Branch::Thane, false) => {
                        Horizon::prepare_thane_variable_pull(&[active], pull, workers)
                    }
                    (Branch::Slayer, false) => {
                        Horizon::prepare_slayer_variable_pull(&[active], pull, workers)
                    }
                }
                .unwrap();
                for m in &mut models {
                    m.set_variable_timing(SlayerTiming::M70).unwrap();
                }
                print!("{control:?},{branch:?},{race},");
                let mut extra = String::from(",,,");
                let f = if mode == "exact" {
                    match models[0].exact(duration, 32768) {
                        Err(Failure::Chain(markov::Error::TooManyStates)) => {
                            println!("limit,{ms},{seed},{groups},,,,,,,,,,{ratings}");
                            continue;
                        }
                        r => r.unwrap(),
                    }
                } else {
                    assert!(paired || mode == "sample");
                    let (scores, gains) =
                        Horizon::compare(&models, duration, seed, groups, workers).unwrap();
                    if paired {
                        let base = scores[0];
                        assert_eq!(base.racial_casts, 0.);
                        assert_eq!(scores[1], scores[2]);
                        assert_eq!(gains[0], gains[1]);
                        let gain = gains[0];
                        extra = format!(
                            "{},{},{},{}",
                            base.dps, base.standard_error, gain.percent, gain.standard_error_pp
                        );
                        scores[1]
                    } else {
                        scores[0]
                    }
                };
                assert!((f.racial_seconds - live.min(ms as f64 / 1000.)).abs() < 1e-8);
                assert!((f.racial_casts - 1.).abs() < 1e-8);
                println!(
                    "ok,{ms},{seed},{groups},{},{},{},{},{},{extra},{ratings}",
                    f.work, f.dps, f.standard_error, f.racial_casts, f.racial_seconds
                );
            }
        }
    }
}
