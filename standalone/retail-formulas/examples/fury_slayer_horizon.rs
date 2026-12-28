//! MID1|MID2 exact|fixed|charge DURATION_US BUDGET SEED WORKERS [blade|unhinged]
//! For exact, supply a state cap and seed 0. Otherwise supply a sample count.
//! Exact and fixed use one reduced Slayer build and a 50 ms off-hand delay.
//! Charge pairs controls against the base over the full delay distribution.
//! A positive gain means the omission improved DPS. The blade flag includes
//! four more selected talents and replaces the five original charge controls
//! with six Bladestorm controls. The unhinged flag also adds Reap, Unhinged
//! and Opportunist. The omit column lists all removed entries
//! relative to that base, separated by commas (0 for the base).
#[path = "support/mid.rs"]
mod mid;

use retail_formulas::{
    fury::{
        analytical::Failure,
        rotation::hybrid::{Horizon, Pull},
    },
    markov,
};

const HEADER: &str = concat!(
    "profile\tmode\tduration_us\tbudget\tseed\toff_hand_us\tomit\tentries\t",
    "included\tomitted\tomnium\tstatus\tdps\tse\tgain_pct\tgain_se_pp\t",
    "slayer_dps\texecutioner_bonus_dps\tslayer_hits\tdemise_grants\todyn_dps\t",
    "wounds_dps\tbloodbath_dot_dps\treck_seconds\treck_casts\texecute_casts\t",
    "rampage_casts\todyn_casts\tfinal_interval_damage\tdecisions\t",
    "gushing_dps\trend_dps\tgushing_applications\trend_applications"
);
const BLADE_FIELDS: &str = concat!(
    "\tbladestorm_dps\tbladestorm_casts\tbladestorm_ticks\tbladestorm_rage",
    "\tbolt_dps\tbolt_casts\tlocked_seconds\tdemise_stacks_spent\toverwhelmed_seconds\tblade_cdr_seconds"
);
const FIXED: Pull = Pull {
    charge: true,
    off_hand_us: 50_000,
};

fn ids(entries: &[u32]) -> String {
    entries
        .iter()
        .map(u32::to_string)
        .collect::<Vec<_>>()
        .join(",")
}

fn main() {
    let mut args = std::env::args().skip(1);
    let name = args.next().unwrap();
    let index = match name.as_str() {
        "MID1" => 1,
        "MID2" => 2,
        _ => panic!("expected MID1 or MID2"),
    };
    let mode = args.next().unwrap();
    let duration_us: u64 = args.next().unwrap().parse().unwrap();
    let budget: usize = args.next().unwrap().parse().unwrap();
    let seed: u64 = args.next().unwrap().parse().unwrap();
    let workers: usize = args.next().unwrap().parse().unwrap();
    let (blade, unhinged) = match args.next().as_deref() {
        None => (false, false),
        Some("blade") => (true, false),
        Some("unhinged") => (true, true),
        _ => panic!("expected blade, unhinged or no flag"),
    };
    assert!(args.next().is_none() && workers > 0 && duration_us > 0);
    match mode.as_str() {
        "exact" => assert!(budget > 0 && seed == 0),
        "fixed" | "charge" => assert!((2..=u32::MAX as usize).contains(&budget)),
        _ => panic!("expected exact, fixed or charge"),
    }

    let profiles = match (mode.as_str(), unhinged) {
        ("charge", true) => mid::reap_controls(index, true),
        ("charge", false) => mid::controls(index, blade),
        (_, true) => vec![mid::unhinged_profile(index)],
        (_, false) => vec![mid::profile(index, blade)],
    };
    let inputs: Vec<_> = profiles.iter().map(mid::Profile::candidate).collect();
    let models = if mode == "charge" {
        Horizon::prepare_slayer_charge(&inputs, workers)
    } else {
        Horizon::prepare_slayer_pull(&inputs, FIXED, workers)
    }
    .unwrap();
    let (rows, gains) = if mode == "exact" {
        match models[0].exact(duration_us, budget) {
            Ok(r) => (vec![r], Vec::new()),
            Err(Failure::Chain(markov::Error::TooManyStates)) => (Vec::new(), Vec::new()),
            Err(e) => panic!("exact Slayer calculation failed: {e:?}"),
        }
    } else {
        Horizon::compare(&models, duration_us, seed, budget, workers).unwrap()
    };
    let delay = if mode == "charge" {
        String::new()
    } else {
        FIXED.off_hand_us.to_string()
    };
    let blade_fields = if blade { BLADE_FIELDS } else { "" };
    let extra = if unhinged { mid::UNHINGED_FIELDS } else { "" };
    let header = format!("{HEADER}{blade_fields}{extra}\twork");
    println!("{header}");
    for (i, profile) in profiles.iter().enumerate() {
        let label = profile.omission(&profiles[0]);
        let prefix = format!(
            "{name}\t{mode}\t{duration_us}\t{budget}\t{seed}\t{delay}\t{label}\t{}\t{}\t{}\t{}",
            profile.included.len(),
            ids(&profile.included),
            ids(&profile.omitted),
            ids(&profile.omnium),
        );
        if rows.is_empty() {
            let empty = header.split('\t').skip(12).count();
            println!("{prefix}\tTooManyStates{}", "\t".repeat(empty));
            continue;
        }
        let r = rows[i];
        let (gain, se) = if i == 0 {
            (0., 0.)
        } else {
            let g = gains[i - 1];
            (g.percent, g.standard_error_pp)
        };
        let mut metrics = vec![
            r.dps,
            r.standard_error,
            gain,
            se,
            r.slayer_dps,
            r.executioner_bonus_dps,
            r.slayer_hits,
            r.demise_grants,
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
            r.gushing_dps,
            r.rend_dps,
            r.gushing_applications,
            r.rend_applications,
        ];
        if blade {
            metrics.extend([
                r.bladestorm_dps,
                r.bladestorm_casts,
                r.bladestorm_ticks,
                r.bladestorm_rage,
                r.bolt_dps,
                r.bolt_casts,
                r.locked_seconds,
                r.demise_stacks_spent,
                r.overwhelmed_seconds,
                r.blade_cdr_seconds,
            ]);
        }
        if unhinged {
            metrics.extend(mid::unhinged_metrics(&r));
        }
        let metrics = metrics
            .iter()
            .map(f64::to_string)
            .collect::<Vec<_>>()
            .join("\t");
        println!("{prefix}\tok\t{metrics}\t{}", r.work);
    }
}
