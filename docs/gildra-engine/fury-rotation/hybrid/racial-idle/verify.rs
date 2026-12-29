//! Compare a timed racial against an actor with exactly matching passive stats.
use retail_formulas::fury::equipped::ItemStats;
use retail_formulas::fury::{
    priority::Branch,
    profile::Control,
    rotation::hybrid::{Candidate, Horizon, SlayerTiming},
};

fn main() {
    let workers = std::env::args().nth(1).unwrap().parse().unwrap();
    let groups = std::env::args().nth(2).unwrap().parse::<usize>().unwrap();
    let seed = std::env::args().nth(3).unwrap().parse::<u64>().unwrap();
    let duration = std::env::args()
        .nth(4)
        .map_or(120_000_000, |x| x.parse::<u64>().unwrap());
    assert!(matches!(duration, 119_749_000 | 120_000_000));
    println!("control\tbranch\trace\tseed\tgroups\tstrength\tattack_haste\treck_casts\tcasts\tseconds\tbase_dps\tbase_se\tdps\tse\tdelta_pct\tse_pp\tbase_rows\trows\tbase_rampage\trampage\tduration_us");
    for (control, raw) in [
        (
            Control::Elkardia,
            include_str!("../../../../../standalone/fury-poc/hero.simc"),
        ),
        (
            Control::Mid1,
            include_str!("../../../../../standalone/fury-poc/inputs/MID1.simc"),
        ),
        (
            Control::Mid2,
            include_str!("../../../../../standalone/fury-poc/inputs/MID2.simc"),
        ),
    ] {
        let (cases, key) = if control == Control::Elkardia {
            (include_str!("../graph-cases/cases.tsv"), "branch-81")
        } else {
            (include_str!("../rank-paths/cases.tsv"), "Thane-112285-1")
        };
        let build = cases
            .lines()
            .map(|line| line.split('\t').collect::<Vec<_>>())
            .find(|f| f[0] == key && f[2] == "1")
            .unwrap()[3];
        let old = raw
            .lines()
            .find(|line| line.starts_with("talents="))
            .unwrap();
        let other = raw.replacen(old, &format!("talents={build}"), 1);
        let mut branches = [false; 2];
        for source in [raw, other.as_str()] {
            let actor = control.load_static(source).unwrap();
            assert_eq!(
                actor.excluded_omnium().len(),
                if control == Control::Mid2 { 5 } else { 0 }
            );
            let branch = actor.branch();
            branches[usize::from(branch == Branch::Thane)] = true;
            let equipped = actor.candidate();
            for (race, strength) in [("orc", 3.), ("troll", 1.)] {
                let mut adjusted = equipped.items.to_vec();
                adjusted.push(ItemStats {
                    strength,
                    ..Default::default()
                });
                let neutral = Candidate {
                    race: "pandaren",
                    items: &adjusted,
                    ..equipped
                };
                let active = Candidate { race, ..equipped };
                let stats = [neutral, active].map(|c| {
                    let s = c.build.precombat(c.race, c.items, c.full_plate).unwrap();
                    [
                        s.strength,
                        s.attack_power,
                        s.armor,
                        s.crit,
                        s.attack_haste,
                        s.mastery_points,
                        s.mastery,
                        s.damage_versatility,
                    ]
                });
                assert_eq!(stats[0], stats[1]);
                let prepare = |input: &[Candidate<'_>]| {
                    let mut models = match branch {
                        Branch::Thane => Horizon::prepare_thane_variable_charge(input, workers),
                        Branch::Slayer => Horizon::prepare_slayer_variable_charge(input, workers),
                    }
                    .unwrap();
                    for m in &mut models {
                        m.set_variable_timing(SlayerTiming::M70).unwrap();
                    }
                    models
                };
                let pair = prepare(&[neutral, active, neutral, active]);
                let solve = |models: &[Horizon]| {
                    Horizon::compare(models, duration, seed, groups, workers).unwrap()
                };
                let (scores, gains) = solve(&pair);
                assert_eq!(scores[..2], scores[2..]);
                assert_eq!(gains[0], gains[2]);
                let (base, timed) = (scores[0], scores[1]);
                assert_eq!(base.racial_casts, 0.);
                assert_eq!(base.racial_seconds, 0.);
                if groups <= 128 {
                    assert_eq!(base, solve(&prepare(&[neutral])).0[0]);
                    assert_eq!(timed, solve(&prepare(&[active])).0[0]);
                }
                let expected = match race {
                    "orc" => 15.,
                    _ if timed.reck_casts == 0. => 0.,
                    _ => 12.,
                };
                assert!((timed.racial_seconds - expected).abs() < 1e-8);
                assert_eq!(timed.racial_casts, f64::from(expected > 0.));
                if race == "orc" && duration < 119_750_000 {
                    assert_eq!(base.rampage_casts, timed.rampage_casts);
                    assert_eq!(base.decisions, timed.decisions);
                    assert_eq!(base.work, timed.work);
                    assert!(base.dps < timed.dps);
                }
                if expected == 0. {
                    assert_eq!(base, timed);
                }
                print!("{control:?}\t{branch:?}\t{race}\t{seed}\t{groups}");
                for v in [
                    stats[0][0],
                    stats[0][4],
                    timed.reck_casts,
                    timed.racial_casts,
                    timed.racial_seconds,
                    base.dps,
                    base.standard_error,
                    timed.dps,
                    timed.standard_error,
                    gains[0].percent,
                    gains[0].standard_error_pp,
                ] {
                    assert!(v.is_finite());
                    print!("\t{v}");
                }
                println!(
                    "\t{}\t{}\t{}\t{}\t{duration}",
                    base.work, timed.work, base.rampage_casts, timed.rampage_casts
                );
            }
        }
        assert_eq!(branches, [true; 2]);
    }
}
