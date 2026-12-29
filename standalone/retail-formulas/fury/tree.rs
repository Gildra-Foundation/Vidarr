//! Retail version 2 loadouts for tree 850. Structural validity is separate
//! from the mechanics supported by a particular solver.
use crate::{
    loadout::{self, Loadout, PinError},
    talent, Error,
};

struct Rule {
    node: u32,
    max: u8,
    free: bool,
    gate: u8,
    need: u32,
    parents: &'static [u32],
    levels: &'static [(u8, u8)],
}
include!("tree_data.rs");

fn index(id: u32) -> Option<usize> {
    RULES.binary_search_by_key(&id, |r| r.node).ok()
}

impl Rule {
    fn cap(&self, level: u8) -> u8 {
        if self.levels.is_empty() {
            return self.max;
        }
        self.levels
            .iter()
            .rev()
            .find(|(min, _)| level >= *min)
            .map_or(0, |p| p.1)
    }
}

#[derive(Debug, PartialEq, Eq, Clone, Copy)]
pub struct Points {
    pub class: u8,
    pub spec: u8,
    pub hero: u8,
}

#[derive(Debug, PartialEq)]
pub enum Invalid {
    Encoding(PinError),
    Level(u8),
    Selector,
    MissingGrant(u32),
    Inactive(u32),
    Budget { spent: Points, limit: Points },
    Gate { node: u32, required: u8, prior: u8 },
    Parent(u32),
    Requires { node: u32, prerequisite: u32 },
}

pub struct Checked {
    pub selected: Loadout,
    pub hero: u16,
    pub spent: Points,
    pub limit: Points,
}

impl Points {
    pub fn available(level: u8) -> Result<Self, Invalid> {
        if !(81..=90).contains(&level) {
            return Err(Invalid::Level(level));
        }
        // At 80: 31 class, 30 specialization, 10 hero. Starting at 81
        // spend the next ten points in spec/class/hero order.
        let extra = level - 80;
        Ok(Self {
            class: 31 + (extra + 1) / 3,
            spec: 30 + (extra + 2) / 3,
            hero: 10 + extra / 3,
        })
    }
}

// A known version-2 export supplies the tree identifier. A zero identifier
// is an exception only for the two byte-identical archived MID loadouts.
pub(super) const ELKARDIA: &str = "CgEASWsDSHNyPDXnbxuIhH3ZdDAAAAAAgGDmxMzyyMjZmxYmZmZmZmZ2GGMzYegZmBAACgNwmRjZAxCGWAMgFAYmBYwsZmxMMG";
pub(super) const MID: &str = "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgGDzMmZ2MzMzMDjZmZGzMzsMzMmZmZzYmBAAixy2ALgJYGmAzwGwMDjNAAYmhxYYMYM";

/// Check only the tree, including the encoded grants, point gates, choice
/// order and cross-tree prerequisites. Allows unspent points. A caller that
/// scores an actor must also check its actual specialization and mechanics.
pub fn decode(text: &str, level: u8) -> Result<Checked, Invalid> {
    let limit = Points::available(level)?;
    let reference = if level == 90 && text == MID {
        MID
    } else {
        ELKARDIA
    };
    let bind = |node, max| {
        let rule = &RULES[index(node).ok_or(Error::Spec)?];
        if rule.max != max {
            return Err(Error::Rank);
        }
        Ok((rule.cap(level), rule.free))
    };
    let selected =
        loadout::decode_bound(72, text, reference, Some(&bind)).map_err(Invalid::Encoding)?;
    let hero = selected
        .active
        .iter()
        .map(|s| s.talent())
        .find(|t| t.tree == 4)
        .ok_or(Invalid::Selector)?
        .hero;
    // Inspect the serialized allocation before automatic grants are added.
    let mut ranks = [0u8; RULES.len()];
    let mut trees = [0u8; RULES.len()];
    for &(id, rank) in &selected.allocated {
        let t = talent(id).expect("decoder checked entry");
        let i = index(t.node).expect("bound node");
        let rule = &RULES[i];
        if t.tree == 3 && t.hero != hero {
            if !rule.free {
                return Err(Invalid::Inactive(t.node));
            }
            continue;
        }
        // A tiered entry is emitted only after its preceding rank is full.
        ranks[i] += rank;
        trees[i] = t.tree;
    }
    for choice in &selected.active {
        let t = choice.talent();
        let i = index(t.node).expect("active grant in static catalog");
        if RULES[i].free && ranks[i] == 0 {
            return Err(Invalid::MissingGrant(t.node));
        }
    }
    let mut points = [0u8; 3];
    for (i, rule) in RULES.iter().enumerate() {
        if ranks[i] == 0 || rule.free || trees[i] == 4 {
            continue;
        }
        points[usize::from(trees[i] - 1)] += ranks[i];
    }
    let [class, spec, hero_points] = points;
    let spent = Points {
        class,
        spec,
        hero: hero_points,
    };
    if class > limit.class || spec > limit.spec || hero_points > limit.hero {
        return Err(Invalid::Budget { spent, limit });
    }
    for (i, rule) in RULES.iter().enumerate() {
        if ranks[i] == 0 {
            continue;
        }
        if rule.gate != 0 {
            // No node behind this gate can pay for opening the gate.
            let prior = RULES
                .iter()
                .enumerate()
                .filter(|(j, r)| trees[*j] == trees[i] && !r.free && r.gate < rule.gate)
                .map(|(j, _)| ranks[j])
                .sum::<u8>();
            if prior < rule.gate {
                return Err(Invalid::Gate {
                    node: rule.node,
                    required: rule.gate,
                    prior,
                });
            }
        }
        if !rule.parents.is_empty()
            && !rule.parents.iter().any(|&id| {
                let j = index(id).expect("parent in static catalog");
                ranks[j] == RULES[j].cap(level)
            })
        {
            return Err(Invalid::Parent(rule.node));
        }
        if rule.need != 0 && ranks[index(rule.need).expect("cross-tree prerequisite")] == 0 {
            return Err(Invalid::Requires {
                node: rule.node,
                prerequisite: rule.need,
            });
        }
    }
    Ok(Checked {
        selected,
        hero,
        spent,
        limit,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::{BTreeMap, BTreeSet};

    #[test]
    fn all_fury_entries_match_the_rank_table_and_visible_rules() {
        let mut ids = BTreeSet::new();
        let mut count = 0;
        for t in crate::TALENTS
            .iter()
            .chain(crate::SELECTORS)
            .filter(|t| t.specs.contains(&72) && t.tree < 5)
        {
            let rule = &RULES[index(t.node).unwrap()];
            assert_eq!(rule.free, t.granted.contains(&72));
            if !t.tiered {
                assert_eq!(t.ranks, rule.max);
            }
            count += 1;
            ids.insert(rule.node);
        }
        assert_eq!((ids.len(), count), (107, 124));
        assert_eq!(
            ids.into_iter().collect::<Vec<_>>(),
            RULES.iter().map(|r| r.node).collect::<Vec<_>>()
        );
        assert_eq!(RULES.iter().map(|r| r.parents.len()).sum::<usize>(), 151);
    }

    #[test]
    fn full_rank_uses_level_before_tier_expansion() {
        for (text, level, cost, hero, apex) in [
            (ELKARDIA, 81, (31, 31, 10), 61, vec![(137004, 1)]),
            (
                MID,
                90,
                (34, 34, 13),
                60,
                vec![(137004, 1), (137003, 2), (137002, 1)],
            ),
        ] {
            let checked = decode(text, level).unwrap();
            let Points {
                class,
                spec,
                hero: points,
            } = checked.spent;
            assert_eq!(checked.spent, checked.limit);
            assert_eq!((class, spec, points), cost);
            assert_eq!(checked.hero, hero);
            let tiers = checked
                .selected
                .allocated
                .iter()
                .copied()
                .filter(|(id, _)| talent(*id).unwrap().tiered)
                .collect::<Vec<_>>();
            assert_eq!(tiers, apex);
            println!("level={level} hero={hero} spent={cost:?} apex={tiers:?}");
        }
        assert!(decode(MID, 81).is_err());
        assert!(decode(&MID.replace("Mz", "M0"), 90).is_err());
        for (i, (a, b, c, cap)) in [
            (31, 31, 10, 1),
            (32, 31, 10, 1),
            (32, 31, 11, 1),
            (32, 32, 11, 3),
            (33, 32, 11, 3),
            (33, 32, 12, 3),
            (33, 33, 12, 3),
            (34, 33, 12, 3),
            (34, 33, 13, 3),
            (34, 34, 13, 4),
        ]
        .into_iter()
        .enumerate()
        {
            let level = 81 + i as u8;
            assert_eq!(
                Points::available(level),
                Ok(Points {
                    class: a,
                    spec: b,
                    hero: c
                })
            );
            assert_eq!(RULES[index(110412).unwrap()].cap(level), cap);
        }
        for level in [0, 80, 91, 255] {
            assert!(matches!(decode(ELKARDIA, level), Err(Invalid::Level(_))));
        }
    }

    #[test]
    fn independent_exports_check_gates_grants_and_paths() {
        let cases = std::fs::read_to_string(
            "../../docs/gildra-engine/fury-rotation/hybrid/graph-cases/cases.tsv",
        )
        .unwrap();
        let mut names = BTreeSet::new();
        let mut inputs = BTreeSet::new();
        let mut categories = BTreeMap::new();
        let mut valid = 0;
        let mut differences = 0;
        for line in cases.lines().skip(1) {
            let fields: Vec<_> = line.split('\t').collect();
            let [name, level, legal, text, category] = fields[..] else {
                panic!("case fields")
            };
            let level = level.parse().unwrap();
            assert!(names.insert(name) && inputs.insert((level, text)));
            let result = decode(text, level);
            if category == "missing_grant" {
                assert!(matches!(&result, Err(Invalid::MissingGrant(_))), "{name}");
            }
            if result.is_ok() != (legal == "1") {
                if differences < 12 {
                    println!("mismatch {name} {category} {:?}", result.err());
                }
                differences += 1;
            } else {
                valid += usize::from(result.is_ok());
                *categories.entry(category).or_insert(0) += 1;
            }
        }
        println!(
            "{} cases, {valid} accepted, {differences} differences, {categories:?}",
            inputs.len()
        );
        assert_eq!(differences, 0);
        assert_eq!((inputs.len(), valid), (450, 240));
    }
}
