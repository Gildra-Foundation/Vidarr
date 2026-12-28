//! MID1|MID2 pick|full|separate SEED WORKERS GROUPS [CONFIRM_GROUPS]
//! Three binary Slayer nodes on the original 75-entry characters.
//! Separate computes only the marginal forecasts, without paired comparisons.
#[allow(dead_code)]
#[path = "support/mid.rs"]
mod mid;
use retail_formulas::fury::rotation::hybrid::{Forecast, Horizon, Ranked, SlayerTiming};
use std::io::{self, Write};

const DURATION_US: u64 = 120_000_000;
const SWAPS: [(u32, u32); 3] = [(117383, 123409), (123770, 117384), (117392, 123408)];

fn profiles(index: usize) -> Vec<mid::Profile> {
    let base = mid::speed_profile(index);
    (0..8)
        .map(|mask| {
            let changes: Vec<_> = SWAPS
                .iter()
                .enumerate()
                .filter(|(i, _)| mask & (1 << i) != 0)
                .map(|(_, pair)| *pair)
                .collect();
            base.choices(&changes)
        })
        .collect()
}

fn prefix(stage: &str, mask: usize, seed: u64, count: usize, f: Forecast) {
    print!(
        "{stage},{mask},{seed},{count},{},{},{},{},{},{},{},{},{}",
        f.dps,
        f.standard_error,
        f.brutal_finish_bonus_dps,
        f.bladestorm_dps,
        f.unhinged_dps,
        f.gushing_dps,
        f.bloodbath_dot_dps,
        f.rampage_casts,
        f.decisions
    );
}
fn save(stage: &str, rows: &[Ranked]) {
    for r in rows {
        let s = r.standing;
        prefix(stage, s.index, r.seed, r.groups, r.forecast);
        println!(
            ",{},{},{},{}",
            s.gain_pct,
            s.standard_error_pp,
            r.rank,
            u8::from(s.contender)
        );
    }
    io::stdout().flush().unwrap();
}

fn main() {
    let mut args = std::env::args().skip(1);
    let index = match args.next().as_deref() {
        Some("MID1") => 1,
        Some("MID2") => 2,
        _ => panic!("expected MID1 or MID2"),
    };
    let mode = args.next().unwrap();
    let seed = args.next().unwrap().parse().unwrap();
    let workers = args.next().unwrap().parse().unwrap();
    let groups = args.next().unwrap().parse().unwrap();
    let confirmation = args.next().map(|n| n.parse::<usize>().unwrap());
    assert!(args.next().is_none() && confirmation.is_some() == (mode == "pick"));
    let profiles = profiles(index);
    let inputs: Vec<_> = profiles.iter().map(mid::Profile::candidate).collect();
    let mut models = Horizon::prepare_slayer_variable_charge(&inputs, workers).unwrap();
    for m in &mut models {
        m.set_slayer_timing(SlayerTiming::M70).unwrap();
    }
    println!("stage,mask,seed,groups,dps,se,brutal,blade,unhinged,gushing,bath,rampages,decisions,gain_pct,gain_se_pp,rank,contender");
    match mode.as_str() {
        "pick" => {
            let screen =
                Horizon::screen(&models, DURATION_US, seed, groups, workers, 5, 2.).unwrap();
            save("screen", screen.ranking());
            save(
                "verify",
                &screen.verify(confirmation.unwrap(), workers).unwrap(),
            );
        }
        "full" => save(
            "full",
            Horizon::screen(&models, DURATION_US, seed, groups, workers, 1, 2.)
                .unwrap()
                .ranking(),
        ),
        "separate" => {
            for (mask, m) in models.iter().enumerate() {
                let (rows, _) =
                    Horizon::compare(std::slice::from_ref(m), DURATION_US, seed, groups, workers)
                        .unwrap();
                prefix("separate", mask, seed, groups, rows[0]);
                println!(",,,,");
            }
        }
        _ => panic!("expected pick, full or separate"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use retail_formulas::{spec, talent};
    use std::collections::BTreeSet;

    #[test]
    fn all_slayer_nodes_are_covered_on_both_profiles() {
        let catalog: BTreeSet<_> = spec(72)
            .unwrap()
            .nodes
            .iter()
            .flat_map(|node| node.iter().copied())
            .filter(|&id| talent(id).is_some_and(|t| t.tree == 3 && t.hero == 60))
            .collect();
        assert_eq!(catalog.len(), 17);
        for index in 1..=2 {
            let variants = profiles(index);
            let mut covered = BTreeSet::new();
            for p in variants {
                assert_eq!(p.included.len(), 75);
                assert!(p.omitted.is_empty());
                let hero: BTreeSet<_> = p
                    .included
                    .iter()
                    .copied()
                    .filter(|id| catalog.contains(id))
                    .collect();
                assert_eq!(hero.len(), 14);
                covered.extend(hero);
            }
            assert_eq!(covered, catalog);
        }
    }
}
