//! WORKERS GROUPS [variable|batch]. Probe all positive Warrior, Fury and Thane ranks
//! against the original level-81 profile. Never impute unsupported DPS.
//! Both variable modes use M70 timing. Batch shares equivalent stat tables.
#[path = "support/catalog.rs"]
mod catalog;
#[path = "support/elkardia.rs"]
mod elkardia;
use retail_formulas::{
    armor::Armor,
    fury::{
        analytical::Failure,
        rotation::{
            hybrid::{Candidate, Horizon, SlayerTiming},
            Grid, Resolution,
        },
        Fury,
    },
    talent,
};

const THANE: u16 = 61;
const SEED: u64 = 510071;

fn selected() -> Vec<catalog::Entry> {
    elkardia::entries(
        true,
        &[
            112281, 119139, 134032, 137004, 137003, 137002, 136451, 136735,
        ],
    )
}

fn candidate(build: &Fury) -> Candidate<'_> {
    Candidate {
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
    }
}

fn prepare(entries: &[catalog::Entry], workers: usize, variable: bool) -> Result<Horizon, Failure> {
    let build = elkardia::control(entries, 0);
    let input = candidate(&build);
    if variable {
        let mut model = Horizon::prepare_thane_variable_charge(&[input], workers)?
            .pop()
            .unwrap();
        model.set_variable_timing(SlayerTiming::M70)?;
        Ok(model)
    } else {
        Ok(Horizon::prepare_charge(&[input], workers)?.pop().unwrap())
    }
}

fn main() {
    let mut args = std::env::args().skip(1);
    let workers = args.next().unwrap().parse().unwrap();
    let groups = args.next().unwrap().parse().unwrap();
    let (variable, batch) = match args.next().as_deref() {
        None => (false, false),
        Some("variable") => (true, false),
        Some("batch") => (true, true),
        Some(_) => panic!("expected WORKERS GROUPS [variable]"),
    };
    assert!(args.next().is_none() && workers > 0 && groups >= 2);
    let original = selected();
    let cases = catalog::variants(&original, THANE);
    let mut models = Vec::new();
    let mut slots = Vec::new();
    if batch {
        let mut builds = Vec::new();
        for (&(id, _), entries) in &cases {
            let b = elkardia::control(entries, 0);
            match b.check_variable_thane_talents() {
                Ok(()) => {
                    slots.push(Ok(builds.len()));
                    builds.push(b);
                }
                Err(Failure::UnsupportedTalent(blocker)) if id != 0 => slots.push(Err(blocker)),
                Err(e) => panic!("cannot check entry {id}: {e:?}"),
            }
        }
        let inputs: Vec<_> = builds.iter().map(candidate).collect();
        models = Horizon::prepare_thane_variable_charge(&inputs, workers).unwrap();
        for m in &mut models {
            m.set_variable_timing(SlayerTiming::M70).unwrap();
        }
    } else {
        for (&(id, _), entries) in &cases {
            match prepare(entries, workers, variable) {
                Ok(m) => {
                    slots.push(Ok(models.len()));
                    models.push(m);
                }
                Err(Failure::UnsupportedTalent(blocker)) if id != 0 => slots.push(Err(blocker)),
                Err(e) => panic!("cannot prepare entry {id}: {e:?}"),
            }
        }
    }
    let (forecasts, gains) = Horizon::compare(&models, 120_000_000, SEED, groups, workers).unwrap();
    println!("profile\tentry\trank\tname\tremoved\tentries\tseed\tgroups\tdps\tse\tgain_pct\tgain_se_pp\tlightning\trampages\tstatus");
    for ((&(id, rank), entries), slot) in cases.iter().zip(slots) {
        let name = talent(id).map_or("Base", |t| t.name);
        let dropped = catalog::removed(&original, entries);
        print!(
            "Elkardia\t{id}\t{rank}\t{name}\t{dropped}\t{}\t",
            entries.len()
        );
        match slot {
            Ok(i) => {
                let f = forecasts[i];
                let (gain, se) = if i == 0 {
                    (0., 0.)
                } else {
                    (gains[i - 1].percent, gains[i - 1].standard_error_pp)
                };
                println!(
                    "{SEED}\t{groups}\t{}\t{}\t{gain}\t{se}\t{}\t{}\tok",
                    f.dps, f.standard_error, f.lightning_dps, f.rampage_casts
                );
            }
            Err(id) => println!("\t\t\t\t\t\t\t\tunsupported_{id}"),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    fn blocked_ranks(variable: bool) -> Vec<(u32, u8, u32)> {
        let all = catalog::catalog(THANE);
        assert_eq!(all.len(), 115);
        assert_eq!(all.iter().map(|e| e.0).collect::<BTreeSet<_>>().len(), 105);
        let original = selected();
        let cases = catalog::variants(&original, THANE);
        assert_eq!(cases.len(), 46);
        assert_eq!(
            cases.values().flatten().copied().collect::<BTreeSet<_>>(),
            all
        );
        let mut blocked = Vec::new();
        for ((id, rank), entries) in cases {
            match prepare(&entries, 1, variable) {
                Ok(_) => (),
                Err(Failure::UnsupportedTalent(blocker)) => blocked.push((id, rank, blocker)),
                Err(e) => panic!("unexpected failure on {id}@{rank}: {e:?}"),
            }
        }
        blocked
    }

    #[test]
    fn report_every_missing_rank_including_a_blocker_on_a_different_node() {
        assert_eq!(
            blocked_ranks(false),
            [
                (112205, 1, 117402),
                (112224, 1, 112224),
                (112224, 2, 112224),
                (112267, 1, 112267),
                (112271, 1, 112271),
                (112275, 1, 112275),
                (112285, 1, 117402),
                (117382, 1, 117402),
                (118833, 1, 118833),
                (136449, 1, 136449)
            ]
        );
    }

    #[test]
    fn variable_clock_accepts_all_haste_ranks_and_cold_steel() {
        assert_eq!(
            blocked_ranks(true),
            [
                (112205, 1, 117402),
                (112285, 1, 117402),
                (117382, 1, 117402),
                (118833, 1, 118833),
            ]
        );
    }
}
