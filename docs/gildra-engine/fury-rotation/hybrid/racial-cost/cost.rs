//! Identical action law, fixed opening delay and health curve in both modes.
use retail_formulas::{
    fury::{
        analytical::Failure,
        priority::Branch,
        profile::Control,
        rotation::hybrid::{Candidate, Horizon, Pull, SlayerTiming},
    },
    markov,
};
fn main() {
    let mode = std::env::args().nth(1).unwrap();
    let raw = include_str!("../../../../../standalone/fury-poc/hero.simc");
    let slayer = include_str!("../graph-cases/cases.tsv")
        .lines()
        .map(|line| line.split('\t').collect::<Vec<_>>())
        .find(|f| f[0] == "branch-81" && f[2] == "1")
        .unwrap()[3];
    let input = raw.replacen(
        raw.lines()
            .find(|line| line.starts_with("talents="))
            .unwrap(),
        &format!("talents={slayer}"),
        1,
    );
    let pull = Pull {
        charge: true,
        off_hand_us: 50_000,
    };
    let mut args = std::env::args().skip(2);
    let duration = args.next().map(|d| d.parse::<u64>().unwrap());
    assert!(args.next().is_none());
    println!("branch\trace\tms\tstatus\twork\tdps\tse\tcasts\tseconds");
    for (branch, source) in [(Branch::Thane, raw), (Branch::Slayer, input.as_str())] {
        let actor = Control::Elkardia.load_static(source).unwrap();
        assert!(actor.branch() == branch);
        for race in ["orc", "troll"] {
            let input = [Candidate {
                race,
                ..actor.candidate()
            }];
            let mut models = match branch {
                Branch::Thane => Horizon::prepare_thane_variable_pull(&input, pull, 1),
                Branch::Slayer => Horizon::prepare_slayer_variable_pull(&input, pull, 1),
            }
            .unwrap();
            models[0].set_variable_timing(SlayerTiming::M70).unwrap();
            for ms in [1300, 2600, 3900, 6000, 12000, 15000, 16000, 120000] {
                if duration.is_some_and(|d| d != ms) {
                    continue;
                }
                let result = match mode.as_str() {
                    "exact" => models[0].exact(ms * 1000, 32768),
                    "sample" => {
                        Horizon::compare(&models, ms * 1000, 1682479, 1024, 1).map(|p| p.0[0])
                    }
                    _ => panic!("exact or sample"),
                };
                print!("{branch:?}\t{race}\t{ms}\t");
                match result {
                    Ok(f) => {
                        let live = if race == "orc" { 15.0_f64 } else { 12. };
                        assert!((f.racial_seconds - live.min(ms as f64 / 1000.)).abs() < 1e-8);
                        assert!((f.racial_casts - 1.).abs() < 1e-8);
                        println!(
                            "ok\t{}\t{}\t{}\t{}\t{}",
                            f.work, f.dps, f.standard_error, f.racial_casts, f.racial_seconds
                        );
                    }
                    Err(Failure::Chain(markov::Error::TooManyStates)) if mode == "exact" => {
                        println!("limit\t-\t-\t-\t-\t-")
                    }
                    Err(e) => panic!("{e:?}"),
                }
            }
        }
    }
}
