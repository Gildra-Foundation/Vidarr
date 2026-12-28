//! INPUT CLOCK MODE US BUDGET SEED WORKERS. One stationary target.
//! "timing" compares the lattice, ideal, fixed and distributed clocks
//! in a paired calculation. "mix" and the "thunder" suite probe
//! mechanics without enforcing the point budget or tree paths.
#[path = "support/elkardia.rs"]
mod elkardia;
use retail_formulas::{
    armor::Armor,
    fury::{
        analytical::Failure,
        rotation::{
            hybrid::{Candidate, Horizon, Pull, SlayerTiming},
            Grid, Resolution,
        },
        Fury,
    },
    markov,
};

const PULL: Pull = Pull {
    charge: true,
    off_hand_us: 50_000,
};
const CLOCKS: [&str; 4] = ["lattice", "ideal", "fixed", "distributed"];

const THUNDER: [&str; 15] = [
    "base",
    "clap",
    "blood",
    "snap-only",
    "manual-only",
    "crash",
    "full",
    "snap",
    "flash",
    "no-cap",
    "no-surge",
    "no-storm",
    "no-power",
    "no-rend",
    "haste",
];

// Elkardia already has Storm of Blood, Avatar of the Storm, Storm Surge,
// Capacitance and Burst of Power. Isolate each omission against "flash".
fn thunder_profile(mut entries: Vec<(u32, u8)>, name: &str) -> Fury {
    const CLAP: u32 = 112205;
    const BLOOD: u32 = 117382;
    const AVATAR: u32 = 112285;
    const CRASH: u32 = 117413;
    const SNAP: u32 = 118833;
    const FLASH: u32 = 117394;
    let (added, omit): (&[u32], _) = match name {
        "clap" => (&[CLAP], 0),
        "blood" => (&[CLAP, BLOOD], 0),
        "snap-only" => (&[CLAP, SNAP], 0),
        "manual-only" => (&[CLAP, AVATAR], 0),
        "crash" => (&[CLAP, CRASH], 0),
        "full" => (&[CLAP, BLOOD, AVATAR, CRASH], 0),
        "snap" => (&[CLAP, BLOOD, AVATAR, CRASH, SNAP], 0),
        _ => {
            let omit = match name {
                "flash" => 0,
                "no-cap" => 136068,
                "no-surge" => 136070,
                "no-storm" => 117402,
                "no-power" => 117404,
                "no-rend" => 137472,
                "haste" => {
                    entries.extend(MIX);
                    119112 // Replace Powerful Enrage with Frenzied Enrage.
                }
                _ => panic!("unknown variant"),
            };
            (&[CLAP, BLOOD, AVATAR, CRASH, FLASH], omit)
        }
    };
    entries.extend(added.iter().map(|&id| (id, 1)));
    elkardia::control(&entries, omit)
}

const MIX: [(u32, u8); 5] = [
    (112224, 2),
    (112267, 1),
    (112275, 1),
    (136449, 1),
    (112271, 1),
];

fn profile(name: &str) -> Fury {
    let mut entries = elkardia::entries(
        true,
        &[
            112281, 119139, 134032, 137004, 137003, 137002, 136451, 136735,
        ],
    );
    if name == "base" {
        return elkardia::control(&entries, 0);
    }
    if THUNDER.contains(&name) {
        return thunder_profile(entries, name);
    }
    if name == "mix" {
        entries.extend(MIX);
        return elkardia::control(&entries, 119112);
    }
    let one = match name {
        "wild1" => (112224, 1),
        "wild2" => (112224, 2),
        "enrage" => (112267, 1),
        "frenzy" => (112275, 1),
        "surge" => (136449, 1),
        "cold" => (112271, 1),
        _ => panic!("unknown variant"),
    };
    entries.push(one);
    elkardia::control(&entries, if name == "enrage" { 119112 } else { 0 })
}

fn prepare(names: &[&str], clock: &str, charge: bool, workers: usize) -> Vec<Horizon> {
    let builds: Vec<_> = names.iter().map(|name| profile(name)).collect();
    let inputs: Vec<_> = builds
        .iter()
        .map(|build| Candidate {
            build,
            race: "blood_elf",
            items: &elkardia::GEAR,
            full_plate: true,
            weapons: [&elkardia::MAIN, &elkardia::OFF],
            target: Armor::RAID_81.into(),
            resolution: Resolution {
                rage: Grid::Exact,
                weapon_bins: 1,
            },
        })
        .collect();
    let mut models = match (clock, charge) {
        ("lattice", true) => Horizon::prepare_charge(&inputs, workers),
        ("lattice", false) => Horizon::prepare_pull(&inputs, PULL, workers),
        (_, true) => Horizon::prepare_thane_variable_charge(&inputs, workers),
        (_, false) => Horizon::prepare_thane_variable_pull(&inputs, PULL, workers),
    }
    .unwrap();
    for m in &mut models {
        let settings = match clock {
            "lattice" | "ideal" => continue,
            "fixed" => SlayerTiming::M70_FIXED,
            "distributed" => SlayerTiming::M70,
            _ => panic!("unknown clock"),
        };
        m.set_variable_timing(settings).unwrap();
    }
    models
}

fn main() {
    let mut args = std::env::args().skip(1);
    let name = args.next().unwrap();
    let clock = args.next().unwrap();
    let mode = args.next().unwrap();
    let us: u64 = args.next().unwrap().parse().unwrap();
    let budget: usize = args.next().unwrap().parse().unwrap();
    let seed: u64 = args.next().unwrap().parse().unwrap();
    let workers: usize = args.next().unwrap().parse().unwrap();
    assert!(args.next().is_none() && us > 0 && workers > 0);
    let exact = mode == "exact";
    let charge = mode == "charge";
    assert!(if exact {
        budget > 0 && seed == 0
    } else {
        (charge || mode == "sample") && budget >= 2
    });
    let thunder = name == "thunder" || THUNDER[1..].contains(&name.as_str());
    let (names, clocks, models) = if clock == "timing" {
        assert!(name == "base" && !exact);
        (
            vec!["base"; 4],
            CLOCKS.to_vec(),
            CLOCKS
                .into_iter()
                .flat_map(|t| prepare(&["base"], t, charge, workers))
                .collect(),
        )
    } else {
        let names = if name == "series" {
            assert!(!exact);
            vec![
                "base", "wild1", "wild2", "enrage", "frenzy", "surge", "cold", "mix",
            ]
        } else if name == "thunder" {
            assert!(!exact);
            THUNDER.to_vec()
        } else {
            vec![name.as_str()]
        };
        let models = prepare(&names, &clock, charge, workers);
        let clocks = vec![clock.as_str(); names.len()];
        (names, clocks, models)
    };
    let (rows, gains) = if exact {
        match models[0].exact(us, budget) {
            Ok(f) => (vec![f], vec![]),
            Err(Failure::Chain(markov::Error::TooManyStates)) => (vec![], vec![]),
            Err(e) => panic!("exact calculation failed: {e:?}"),
        }
    } else {
        Horizon::compare(&models, us, seed, budget, workers).unwrap()
    };
    let extra = if thunder {
        "\tavatar_seconds\tavatar_casts\tclap_dps\tclap_casts\tblast_dps\tblast_casts\trend_dps\trend_applications"
    } else {
        ""
    };
    println!("variant\tclock\tmode\tus\tbudget\tseed\toff_us\tstatus\tdps\tse\tgain_pct\tgain_se_pp\tlightning\tbath\tgushing\twounds\todyn\trampages\texecutes\treck_seconds\tdecisions\twork{extra}");
    for (i, (variant, clock)) in names.into_iter().zip(clocks).enumerate() {
        let off = if charge {
            String::new()
        } else {
            PULL.off_hand_us.to_string()
        };
        print!("{variant}\t{clock}\t{mode}\t{us}\t{budget}\t{seed}\t{off}\t");
        let Some(f) = rows.get(i) else {
            print!("limit{}-", "\t".repeat(14));
            for _ in extra.matches('\t') {
                print!("\t-");
            }
            println!();
            continue;
        };
        let (gain, se) = if i == 0 {
            (0., 0.)
        } else {
            (gains[i - 1].percent, gains[i - 1].standard_error_pp)
        };
        print!(
            "ok\t{}\t{}\t{gain}\t{se}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}",
            f.dps,
            f.standard_error,
            f.lightning_dps,
            f.bloodbath_dot_dps,
            f.gushing_dps,
            f.wounds_dps,
            f.odyn_dps,
            f.rampage_casts,
            f.execute_casts,
            f.reck_seconds,
            f.decisions,
            f.work
        );
        if thunder {
            print!(
                "\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}",
                f.avatar_seconds,
                f.avatar_casts,
                f.clap_dps,
                f.clap_casts,
                f.blast_dps,
                f.blast_casts,
                f.rend_dps,
                f.rend_applications
            );
        }
        println!();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn charge_sources_work_without_the_bloodthirst_driver() {
        let models = prepare(
            &["clap", "snap-only", "manual-only"],
            "distributed",
            true,
            2,
        );
        let (rows, _) = Horizon::compare(&models, 35_000_000, 53029, 16, 2).unwrap();
        let [clap, snap, manual] = rows.as_slice() else {
            unreachable!()
        };
        assert_eq!(clap.blast_casts, 0.);
        assert!(clap.clap_casts > 0.);
        assert_eq!(snap.avatar_casts, 0.);
        assert_eq!(manual.avatar_casts, 1.);
        assert_eq!(snap.blast_casts, 1.);
        assert_eq!(manual.blast_casts, 2.);
    }

    #[test]
    fn both_replacements_feed_one_bleed_without_changing_the_rotation() {
        let models = prepare(&["flash", "no-rend"], "distributed", true, 2);
        let (rows, _) = Horizon::compare(&models, 120_000_000, 53029, 16, 2).unwrap();
        let [flash, plain] = rows.as_slice() else {
            unreachable!()
        };
        assert!(flash.clap_casts > 0. && flash.blast_casts > 0.);
        assert_eq!(
            flash.rend_applications,
            flash.clap_casts + flash.blast_casts
        );
        assert!(flash.rend_dps > 0.);
        assert_eq!(plain.rend_dps, 0.);
        assert_eq!(flash.clap_casts, plain.clap_casts);
        assert_eq!(flash.blast_casts, plain.blast_casts);
        assert!((flash.dps - plain.dps - flash.rend_dps).abs() < 1e-8);
    }
}
