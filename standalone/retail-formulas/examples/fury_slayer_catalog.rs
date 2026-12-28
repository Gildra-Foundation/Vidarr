//! Exercise every entry and positive rank in Warrior, Fury and Slayer.
//! These are local changes on equipped profiles, not point-budget-legal builds.
//! Usage: fury_slayer_catalog WORKERS
#[allow(dead_code)]
#[path = "support/mid.rs"]
mod mid;
use retail_formulas::{
    fury::{
        rotation::hybrid::{Candidate, Horizon, SlayerTiming},
        Fury,
    },
    spec, talent,
};
use std::collections::{BTreeMap, BTreeSet};

type Entry = (u32, u8);

fn catalog() -> BTreeSet<Entry> {
    spec(72)
        .unwrap()
        .nodes
        .iter()
        .flat_map(|node| node.iter().copied())
        .filter_map(talent)
        .filter(|t| t.specs.contains(&72))
        .filter(|t| matches!(t.tree, 1 | 2) || t.tree == 3 && t.hero == 60)
        .flat_map(|t| (1..=t.ranks).map(move |r| (t.entry, r)))
        .collect()
}

fn variants(base: &[Entry]) -> BTreeMap<Entry, Vec<Entry>> {
    let mut cases = BTreeMap::from([((0, 0), base.to_vec())]);
    for entry @ (id, rank) in catalog() {
        if base.contains(&entry) {
            continue;
        }
        let t = talent(id).unwrap();
        let mut next = base.to_vec();
        // Lowering the middle tier of Rampaging Berserker also removes
        // the final point. The first point stays active in either case.
        if id == 137003 && rank == 1 {
            next.retain(|e| e.0 != 137002);
        }
        if let Some(slot) = next
            .iter_mut()
            .find(|e| e.0 == id || t.choice && talent(e.0).unwrap().node == t.node)
        {
            *slot = entry;
        } else {
            next.push(entry);
        }
        cases.insert(entry, next);
    }
    cases
}

fn main() {
    let workers = std::env::args().nth(1).unwrap().parse().unwrap();
    println!("profile\tentry\trank\tname\tremoved\tentries\tseed\tgroups\tdps\tse\tgain_pct\tgain_se_pp\tblade\tunhinged\trampages");
    for index in 1..=2 {
        let profile = mid::speed_profile(index);
        let cases = variants(&profile.entries);
        let builds: Vec<_> = cases
            .iter()
            .map(|(key, entries)| {
                Fury::new(entries).unwrap_or_else(|e| panic!("MID{index} {key:?}: {e:?}"))
            })
            .collect();
        let inputs: Vec<_> = builds
            .iter()
            .map(|build| Candidate {
                build,
                ..profile.candidate()
            })
            .collect();
        let mut models = Horizon::prepare_slayer_variable_charge(&inputs, workers).unwrap();
        for m in &mut models {
            m.set_slayer_timing(SlayerTiming::M70).unwrap();
        }
        let groups = 1024;
        let seed = 510061;
        let (rows, gains) = Horizon::compare(&models, 120_000_000, seed, groups, workers).unwrap();
        for (i, ((&(id, rank), entries), row)) in cases.iter().zip(rows).enumerate() {
            let name = talent(id).map_or("Base", |t| t.name);
            let dropped = profile
                .entries
                .iter()
                .filter(|e| !entries.contains(e))
                .map(|(k, r)| format!("{k}@{r}"))
                .collect::<Vec<_>>()
                .join(",");
            let (gain, se) = if i == 0 {
                (0., 0.)
            } else {
                (gains[i - 1].percent, gains[i - 1].standard_error_pp)
            };
            println!("MID{index}\t{id}\t{rank}\t{name}\t{dropped}\t{}\t{seed}\t{groups}\t{}\t{}\t{gain}\t{se}\t{}\t{}\t{}",entries.len(),row.dps,row.standard_error,row.bladestorm_dps,row.unhinged_dps,row.rampage_casts);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn every_positive_rank_reaches_the_variable_solver() {
        let all = catalog();
        assert_eq!(all.len(), 114);
        assert_eq!(all.iter().map(|e| e.0).collect::<BTreeSet<_>>().len(), 104);
        for index in 1..=2 {
            let p = mid::speed_profile(index);
            let cases = variants(&p.entries);
            assert_eq!(cases.len(), 40);
            assert_eq!(
                cases.values().flatten().copied().collect::<BTreeSet<_>>(),
                all
            );
            for (key, entries) in cases {
                let b = Fury::new(&entries).unwrap();
                let c = Candidate {
                    build: &b,
                    ..p.candidate()
                };
                let mut m = Horizon::prepare_slayer_variable_charge(&[c], 1)
                    .unwrap_or_else(|e| panic!("MID{index} {key:?}: {e:?}"));
                m[0].set_slayer_timing(SlayerTiming::M70).unwrap();
            }
        }
    }
}
