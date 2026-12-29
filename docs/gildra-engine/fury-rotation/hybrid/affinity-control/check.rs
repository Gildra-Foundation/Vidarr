//! Same-stat identities for two deterministic effects on live rotation paths.
use retail_formulas::fury::{
    equipped::ItemStats,
    priority::Branch,
    profile::Control,
    rotation::hybrid::{Candidate, Forecast, Horizon, Pull, SlayerTiming},
};
use retail_formulas::{fury::analytical::Failure, markov};

fn close(a: f64, b: f64) {
    assert!((a - b).abs() <= 2e-10 * b.abs().max(1.), "{a} vs {b}");
}

fn verify(branch: Branch, scores: &[Forecast]) {
    let [base, night, dwarf, horde, alliance]: [Forecast; 5] = scores.try_into().unwrap();
    assert_eq!(horde, alliance);
    if branch == Branch::Slayer {
        assert_eq!(base, night);
    }
    close(
        night.dps,
        base.dps + 0.01 * (base.lightning_dps + base.blast_dps),
    );
    close(night.blast_dps, base.blast_dps * 1.01);
    close(night.lightning_dps, base.lightning_dps * 1.01);
    macro_rules! amounts {
        ($($field:ident),*) => { $(close(horde.$field, (base.$field+dwarf.$field)*0.5);)* };
    }
    amounts!(
        dps,
        lightning_dps,
        blast_dps,
        clap_dps,
        slayer_dps,
        reap_dps,
        unhinged_dps,
        bladestorm_dps,
        brutal_finish_bonus_dps,
        bolt_dps,
        gushing_dps,
        rend_dps,
        executioner_bonus_dps,
        odyn_dps,
        wounds_dps,
        bloodbath_dot_dps,
        final_interval_damage
    );
    // Compare counters separately from damage and its uncertainty. A shared
    // transition law must not depend on these passive reward multipliers.
    for f in [night, dwarf, horde] {
        assert_eq!(f.racial_casts, 0.);
        macro_rules! same {
            ($($field:ident),*) => { $(assert_eq!(f.$field,base.$field);)* };
        }
        same!(
            decisions,
            work,
            blast_casts,
            clap_casts,
            avatar_casts,
            avatar_seconds,
            unhinged_bt,
            unhinged_bb,
            unhinged_crits,
            unhinged_rage,
            bladestorm_casts,
            bladestorm_ticks,
            bladestorm_rage,
            bolt_casts,
            locked_seconds,
            demise_stacks_spent,
            overwhelmed_seconds,
            blade_cdr_seconds,
            gushing_applications,
            rend_applications,
            slayer_hits,
            demise_grants,
            reck_seconds,
            racial_seconds,
            reck_casts,
            execute_casts,
            rampage_casts,
            odyn_casts
        );
    }
    for (a, b) in [
        (base.clap_dps, night.clap_dps),
        (base.rend_dps, night.rend_dps),
        (base.gushing_dps, night.gushing_dps),
        (base.wounds_dps, night.wounds_dps),
        (base.bloodbath_dot_dps, night.bloodbath_dot_dps),
        (base.odyn_dps, night.odyn_dps),
    ] {
        assert_eq!(a, b);
    }
}

fn main() {
    let args: Vec<usize> = std::env::args()
        .skip(1)
        .map(|s| s.parse().unwrap())
        .collect();
    let [ms, workers, groups, seed]: [usize; 4] = args.try_into().unwrap();
    let duration = ms as u64 * 1000;
    println!("control,branch,race,ms,seed,groups,work,dps,se,lightning,blast,clap,rend,gain_pct,gain_se_pp");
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
            let races = [
                "pandaren",
                "nightborne",
                "dwarf",
                "haranir_horde",
                "haranir_alliance",
            ];
            let inputs = [2., 4., 0., 2., 2.].map(|strength| {
                let mut v = c.items.to_vec();
                v.push(ItemStats {
                    strength,
                    ..Default::default()
                });
                v
            });
            let actors = std::array::from_fn::<_, 5, _>(|i| Candidate {
                race: races[i],
                items: &inputs[i],
                ..c
            });
            let pull = Pull {
                charge: true,
                off_hand_us: 50_000,
            };
            let mut models = match (branch, ms < 120000) {
                (Branch::Thane, true) => {
                    Horizon::prepare_thane_variable_pull(&actors, pull, workers)
                }
                (Branch::Slayer, true) => {
                    Horizon::prepare_slayer_variable_pull(&actors, pull, workers)
                }
                (Branch::Thane, false) => Horizon::prepare_thane_variable_charge(&actors, workers),
                (Branch::Slayer, false) => {
                    Horizon::prepare_slayer_variable_charge(&actors, workers)
                }
            }
            .unwrap();
            for m in &mut models {
                m.set_variable_timing(SlayerTiming::M70).unwrap();
            }
            let (scores, gains) = if groups == 0 {
                let mut exact = Vec::new();
                for m in &models {
                    match m.exact(duration, 32768) {
                        Err(Failure::Chain(markov::Error::TooManyStates)) if ms == 3900 => (),
                        r => exact.push(r.unwrap()),
                    }
                }
                if exact.is_empty() {
                    for race in races {
                        println!(
                            "{control:?},{branch:?},{race},{ms},{seed},{groups},limit,,,,,,,,"
                        );
                    }
                    continue;
                }
                (exact, Vec::new())
            } else {
                Horizon::compare(&models, duration, seed as u64, groups, workers).unwrap()
            };
            verify(branch, &scores);
            for (i, s) in scores.iter().enumerate() {
                let gain = (s.dps / scores[0].dps - 1.) * 100.;
                let mut se = 0.;
                if i > 0 && groups > 0 {
                    close(gains[i - 1].percent, gain);
                    se = gains[i - 1].standard_error_pp;
                }
                println!("{control:?},{branch:?},{},{ms},{seed},{groups},{},{},{},{},{},{},{},{gain},{se}",
                    races[i],s.work,s.dps,s.standard_error,s.lightning_dps,s.blast_dps,s.clap_dps,s.rend_dps);
            }
        }
    }
}
