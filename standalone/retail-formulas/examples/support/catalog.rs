//! One local change for every missing entry/rank. Point budgets and
//! prerequisite paths are intentionally outside these mechanical probes.
use retail_formulas::{spec, talent};
use std::collections::{BTreeMap, BTreeSet};

pub type Entry = (u32, u8);

pub fn catalog(hero: u16) -> BTreeSet<Entry> {
    spec(72)
        .unwrap()
        .nodes
        .iter()
        .flat_map(|node| node.iter().copied())
        .filter_map(talent)
        .filter(|t| t.specs.contains(&72))
        .filter(|t| matches!(t.tree, 1 | 2) || t.tree == 3 && t.hero == hero)
        .flat_map(|t| (1..=t.ranks).map(move |r| (t.entry, r)))
        .collect()
}

pub fn variants(base: &[Entry], hero: u16) -> BTreeMap<Entry, Vec<Entry>> {
    let mut cases = BTreeMap::from([((0, 0), base.to_vec())]);
    for entry @ (id, rank) in catalog(hero) {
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

pub fn removed(base: &[Entry], entries: &[Entry]) -> String {
    base.iter()
        .filter(|e| !entries.contains(e))
        .map(|(k, r)| format!("{k}@{r}"))
        .collect::<Vec<_>>()
        .join(",")
}
