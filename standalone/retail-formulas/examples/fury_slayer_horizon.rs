//! MID1|MID2 exact|fixed|charge DURATION_US BUDGET SEED WORKERS [blade|unhinged|haste] [ms|queue|ms-queue|response|berserk|async|mean|distributed]
//! For exact, supply a state cap and seed 0. Otherwise supply a sample count.
//! Exact and fixed use one Slayer build and a 50 ms off-hand delay.
//! Charge pairs controls against the base over the full delay distribution.
//! A positive gain means the omission improved DPS. The blade flag includes
//! four more selected talents and replaces the five original charge controls
//! with six Bladestorm controls. The unhinged flag also adds Reap, Unhinged
//! and Opportunist. Haste enables all 75 entries and the variable clocks.
//! The omit column lists all removed entries
//! relative to that base, separated by commas (0 for the base).
#[path = "support/mid.rs"]
mod mid;
#[path = "support/timing.rs"]
mod timing;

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
    let flag = args.next();
    assert!(matches!(
        flag.as_deref(),
        None | Some("blade" | "unhinged" | "haste")
    ));
    let blade = flag.is_some();
    let haste = flag.as_deref() == Some("haste");
    let unhinged = haste || flag.as_deref() == Some("unhinged");
    let timing = if haste { args.next() } else { None };
    assert!(args.next().is_none() && workers > 0 && duration_us > 0);
    match mode.as_str() {
        "exact" => assert!(budget > 0 && seed == 0),
        "fixed" | "charge" => assert!((2..=u32::MAX as usize).contains(&budget)),
        _ => panic!("expected exact, fixed or charge"),
    }

    let charge = mode == "charge";
    let profiles = match (charge, flag.as_deref()) {
        (true, Some("haste")) => mid::speed_controls(index),
        (true, Some("unhinged")) => mid::reap_controls(index, true),
        (true, _) => mid::controls(index, blade),
        (false, Some("haste")) => vec![mid::speed_profile(index)],
        (false, Some("unhinged")) => vec![mid::unhinged_profile(index)],
        (false, _) => vec![mid::profile(index, blade)],
    };
    let inputs: Vec<_> = profiles.iter().map(mid::Profile::candidate).collect();
    let mut models = match (charge, haste) {
        (true, true) => Horizon::prepare_slayer_variable_charge(&inputs, workers),
        (false, true) => Horizon::prepare_slayer_variable_pull(&inputs, FIXED, workers),
        (true, false) => Horizon::prepare_slayer_charge(&inputs, workers),
        (false, false) => Horizon::prepare_slayer_pull(&inputs, FIXED, workers),
    }
    .unwrap();
    timing::apply(&mut models, timing.as_deref());
    let (rows, gains) = if mode == "exact" {
        match models[0].exact(duration_us, budget) {
            Ok(r) => (vec![r], Vec::new()),
            Err(Failure::Chain(markov::Error::TooManyStates)) => (Vec::new(), Vec::new()),
            Err(e) => panic!("exact Slayer calculation failed: {e:?}"),
        }
    } else {
        Horizon::compare(&models, duration_us, seed, budget, workers).unwrap()
    };
    let delay = if charge {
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

#[cfg(test)]
mod tests {
    use super::*;

    const SPEED: [u32; 5] = [112224, 112267, 112275, 136076, 136449];

    #[test]
    fn opening_off_hand_combines_rampage_enrage_with_the_main_crit() {
        for index in 1..=2 {
            let controls = mid::speed_controls(index);
            let full = controls[0].candidate();
            let plain = controls.iter().find(|p| p.omitted == [112224]).unwrap();
            let stats = full
                .build
                .precombat(full.race, full.items, full.full_plate)
                .unwrap();
            let inputs = [full, plain.candidate()];
            let models = Horizon::prepare_slayer_variable_pull(&inputs, FIXED, 2).unwrap();
            for (model, expected) in models.iter().zip([stats.crit, 0.]) {
                // Rampage always opens here. Enrage divides 50 ms by 1.15.
                // A main crit with Wild Strikes first divides by 1.20.
                // Neither outcome changes off-hand damage at contact.
                let damage = |us| model.exact(us, 256).unwrap().dps * us as f64 / 1e6;
                let before = damage(36_231);
                let early = damage(36_232) - before;
                let total = damage(43_479) - before;
                assert!(total > 0.);
                assert!((early / total - expected).abs() < 1e-9);
                assert!((damage(43_478) - before - early).abs() < 1e-9 * total);
            }
        }
    }

    #[test]
    fn fast_base_haste_carries_the_first_rampage_across_a_second_decision() {
        let p = mid::speed_profile(1);
        let mut c = p.candidate();
        let mut items = c.items.to_vec();
        // Artificial rating sweep to exercise a GCD below +900 ms even
        // before any proc. This is a timing test, not a market candidate.
        let mut found = false;
        for rating in (0..20_000).step_by(50) {
            items[0].ratings[1] = f64::from(rating);
            let stats = c.build.precombat(c.race, &items, c.full_plate).unwrap();
            if (820_000.0..880_000.0).contains(&(1.5e6 * stats.attack_haste)) {
                found = true;
                break;
            }
        }
        assert!(found);
        c.items = &items;
        let models = Horizon::prepare_slayer_variable_pull(&[c], FIXED, 1).unwrap();
        let before = models[0].exact(899_999, 5000).unwrap();
        let last = models[0].exact(900_000, 5000).unwrap();
        assert!((before.decisions - 2.).abs() < 1e-10);
        assert!(last.slayer_hits > before.slayer_hits);
        assert!(last.dps * 0.9 > before.dps * 0.899999);
    }

    #[test]
    fn variable_pull_bounds_exact_work_and_samples_the_same_short_window() {
        let duration = 4_000_000;
        for index in 1..=2 {
            let profile = mid::speed_profile(index);
            let inputs = [profile.candidate()];
            assert!(matches!(
                Horizon::prepare_slayer_pull(&inputs, FIXED, 1),
                Err(Failure::UnsupportedTalent(id)) if SPEED.contains(&id)
            ));
            let models = Horizon::prepare_slayer_variable_pull(&inputs, FIXED, 1).unwrap();
            assert!(matches!(
                models[0].exact(duration, 1),
                Err(Failure::Chain(markov::Error::TooManyStates))
            ));
            let exact = models[0].exact(duration, 150_000).unwrap();
            assert_eq!(exact.standard_error, 0.);
            assert!(exact.work > 1 && exact.bladestorm_dps > 0. && exact.unhinged_dps > 0.);
            let (rows, _) = Horizon::compare(&models, duration, 48017, 1024, 3).unwrap();
            let sample = rows[0];
            assert!(
                (sample.dps - exact.dps).abs() <= 5. * sample.standard_error + 1e-10 * exact.dps,
                "MID{index} exact {}, sampled {} ± {}",
                exact.dps,
                sample.dps,
                sample.standard_error
            );
        }
    }

    #[test]
    fn timing_is_part_of_the_sharing_key_and_is_reversible() {
        use retail_formulas::fury::rotation::hybrid::SlayerTiming;
        let p = mid::speed_profile(1);
        let mut models =
            Horizon::prepare_slayer_variable_pull(&[p.candidate(); 2], FIXED, 1).unwrap();
        let run = |m: &[Horizon], n| Horizon::compare(m, 25_000_000, 50141, 128, n).unwrap().0;
        let ideal = run(&models[..1], 1);
        models[1].set_slayer_timing(SlayerTiming::M70).unwrap();
        let corrected = run(&models[1..], 1);
        assert_ne!(ideal, corrected);
        assert_eq!(run(&models, 4), [ideal[0], corrected[0]]);
        models[1]
            .set_slayer_timing(SlayerTiming::default())
            .unwrap();
        assert_eq!(run(&models, 2), [ideal[0]; 2]);
    }

    #[test]
    fn variable_charge_preserves_all_five_talent_contrasts_across_workers() {
        for index in 1..=2 {
            let mut profiles = mid::speed_controls(index);
            profiles.retain(|p| p.omitted.iter().all(|id| SPEED.contains(id)));
            assert_eq!(profiles.len(), SPEED.len() + 2);
            assert!(profiles[0].omitted.is_empty());
            for (p, id) in profiles[1..].iter().zip(SPEED) {
                assert_eq!(p.omitted, [id]);
                assert!(!p.included.contains(&id));
            }
            assert_eq!(
                profiles.last().unwrap().included,
                mid::unhinged_profile(index).included
            );
            let inputs: Vec<_> = profiles.iter().map(mid::Profile::candidate).collect();
            let run = |workers| {
                let models = Horizon::prepare_slayer_variable_charge(&inputs, workers).unwrap();
                Horizon::compare(&models, 120_000_000, 48019, 16, workers).unwrap()
            };
            let serial = run(1);
            assert_eq!(serial, run(4));
            let (rows, gains) = serial;
            assert_eq!(rows.len(), profiles.len());
            assert_eq!(gains.len(), rows.len() - 1);
            for (i, gain) in gains.iter().enumerate() {
                let ratio = rows[i + 1].dps / rows[0].dps;
                assert!((gain.percent - 100. * (ratio - 1.)).abs() < 1e-9);
                assert_ne!(
                    ratio,
                    1.,
                    "MID{index} omitted {:?}",
                    profiles[i + 1].omitted
                );
            }
        }
    }
}
