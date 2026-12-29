//! Resolve one M70 actor before enumerating purchases. These are stat-only
//! controls. The returned actor excludes all gear effects, set activations
//! and Omnium. Never use a matching character name as a variant identifier.
use super::{
    analytical::Failure,
    elkardia,
    equipped::ItemStats,
    priority::Branch,
    rotation::{hybrid::Candidate, Grid, Resolution},
    Fury,
};
use crate::{
    armor::Armor,
    loadout::{self, PinError},
    stock::{self, Weapon},
    Error, SLOT_NAMES,
};
use std::collections::BTreeMap;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Control {
    Elkardia,
    Mid1,
    Mid2,
}

#[derive(Debug, PartialEq)]
pub enum Issue {
    Syntax(usize),
    Duplicate(String),
    Unsupported(String),
    Missing(&'static str),
    Mismatch(&'static str),
    Talents(PinError),
    UnverifiedPath,
    Mechanics(Failure),
    StaticData(Error),
}

pub struct StaticProfile {
    build: Fury,
    branch: Branch,
    race: &'static str,
    gear: Gear,
    omnium: Vec<(u32, u8)>,
}

struct Gear {
    rows: [&'static str; 16],
    stats: [ItemStats; 1],
    full_plate: bool,
    weapons: [&'static Weapon; 2],
}

impl Gear {
    fn resolve(control: Control) -> Result<Self, Error> {
        if control == Control::Elkardia {
            // The original actor and the stock export use different slot orders.
            let mut rows = [""; 16];
            for (row, _) in elkardia::SLOTS {
                let (slot, encoded) = row.split_once('=').ok_or(Error::Entry)?;
                let i = SLOT_NAMES
                    .iter()
                    .position(|&s| s == slot)
                    .ok_or(Error::Entry)?;
                rows[i] = encoded;
            }
            if rows.contains(&"") {
                return Err(Error::Entry);
            }
            return Ok(Self {
                rows,
                stats: elkardia::GEAR,
                full_plate: true,
                weapons: [&elkardia::MAIN, &elkardia::OFF],
            });
        }
        let stock = stock::profile(control.name())
            .filter(|s| s.spec == 72 && s.items.len() == 16)
            .ok_or(Error::Entry)?;
        let gear = stock.gear()?;
        let totals = gear.totals();
        let ratings = gear.ratings();
        let weapon = |i: usize| stock.items[i].weapon.as_ref().ok_or(Error::Entry);
        Ok(Self {
            rows: std::array::from_fn(|i| stock.items[i].encoded),
            stats: [ItemStats {
                strength: totals[0].into(),
                armor: totals[36].into(),
                bonus_armor: totals[37].into(),
                ratings: [
                    ratings.crit,
                    ratings.haste,
                    ratings.mastery,
                    ratings.versatility,
                ],
            }],
            full_plate: stock
                .items
                .iter()
                .filter(|item| matches!(item.slot, 0 | 2 | 4..=9))
                .all(|item| (item.class, item.subclass) == (4, 4)),
            weapons: [weapon(14)?, weapon(15)?],
        })
    }
}

const ELKARDIA: &str = "CgEASWsDSHNyPDXnbxuIhH3ZdDAAAAAAgGDmxMzyyMjZmxYmZmZmZmZ2GGMzYegZmBAACgNwmRjZAxCGWAMgFAYmBYwsZmxMMG";
const MID: &str = "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgGDzMmZ2MzMzMDjZmZGzMzsMzMmZmZzYmBAAixy2ALgJYGmAzwGwMDjNAAYmhxYYMYM";

impl Control {
    fn name(self) -> &'static str {
        match self {
            Self::Elkardia => "Fury81",
            Self::Mid1 => "MID1_Warrior_Fury",
            Self::Mid2 => "MID2_Warrior_Fury",
        }
    }

    /// Until the full path graph is available, permit only point-preserving
    /// choices at the same nodes as the pinned build. Zero-hash exports
    /// have the stricter byte-for-byte rule enforced by decode_pinned.
    fn build(self, encoded: &str, level: u8, branch: Branch) -> Result<Fury, Issue> {
        let reference = if self == Self::Elkardia {
            ELKARDIA
        } else {
            MID
        };
        let selected = loadout::decode_pinned(72, encoded, reference).map_err(Issue::Talents)?;
        if encoded != reference {
            let base = loadout::decode(72, reference).map_err(Issue::StaticData)?;
            if selected.allocated.len() != base.allocated.len()
                || !selected
                    .allocated
                    .iter()
                    .zip(base.allocated)
                    .all(|(&(id, rank), (old, n))| {
                        let [a, b] = [id, old].map(|key| crate::talent(key).unwrap());
                        rank == n
                            && (id == old
                                || (a.choice && b.choice && a.node == b.node && a.hero == b.hero))
                    })
            {
                return Err(Issue::UnverifiedPath);
            }
        }
        let mut entries = Vec::new();
        let mut selector = None;
        for choice in selected.active {
            let t = choice.talent();
            match t.tree {
                1..=3 => entries.push((t.entry, choice.rank())),
                4 => selector = Some(t.hero),
                _ => return Err(Issue::UnverifiedPath),
            }
        }
        if selector
            != Some(match branch {
                Branch::Slayer => 60,
                Branch::Thane => 61,
            })
        {
            return Err(Issue::UnverifiedPath);
        }
        let build = Fury::at_level(&entries, level).map_err(Issue::StaticData)?;
        build
            .check_variable_talents(branch)
            .map_err(Issue::Mechanics)?;
        Ok(build)
    }

    /// M70 with Charge, behind a single raid target. Optional role and
    /// position fields may only confirm these conditions. No overrides.
    pub fn load_static(self, source: &str) -> Result<StaticProfile, Vec<Issue>> {
        let mut issues = Vec::new();
        let mut fields = BTreeMap::new();
        for (i, line) in source.lines().enumerate() {
            let line = line.split('#').next().unwrap().trim();
            if line.is_empty() {
                continue;
            }
            let Some((key, value)) = line
                .split_once('=')
                .map(|(k, v)| (k.trim(), v.trim()))
                .filter(|(k, v)| !k.is_empty() && !v.is_empty())
            else {
                issues.push(Issue::Syntax(i + 1));
                continue;
            };
            if fields.insert(key, value).is_some() {
                issues.push(Issue::Duplicate(key.into()));
            }
        }

        let (level, race, branch) = match self {
            Self::Elkardia => (elkardia::LEVEL, elkardia::RACE, Branch::Thane),
            Self::Mid1 => (90, "pandaren", Branch::Slayer),
            Self::Mid2 => (90, "dwarf", Branch::Slayer),
        };
        let mut check = |key: &'static str, expected: &str, required: bool| match fields.remove(key)
        {
            None if required => issues.push(Issue::Missing(key)),
            Some(value)
                if value != expected
                    && !(key == "warrior" && value == format!("\"{expected}\"")) =>
            {
                issues.push(Issue::Mismatch(key))
            }
            _ => {}
        };
        check("warrior", self.name(), true);
        check("level", &level.to_string(), true);
        check("spec", "fury", true);
        check("race", race, true);
        check("role", "attack", false);
        check("position", "back", false);
        check("source", "default", false);
        let gear = Gear::resolve(self);
        if let Ok(gear) = &gear {
            for (key, value) in SLOT_NAMES.into_iter().zip(gear.rows) {
                check(key, value, true);
            }
        }
        let gear = gear.map_err(|e| issues.push(Issue::StaticData(e))).ok();
        let build = match fields.remove("talents") {
            Some(s) => self
                .build(s, level, branch)
                .map_err(|e| issues.push(e))
                .ok(),
            None => {
                issues.push(Issue::Missing("talents"));
                None
            }
        };
        let omnium = fields
            .remove("omnium_talents")
            .map(|text| {
                let entries = loadout::omnium_entries(text)?;
                crate::select(72, &entries)?;
                Ok::<_, Error>(entries)
            })
            .transpose()
            .unwrap_or_else(|_| {
                issues.push(Issue::Mismatch("omnium_talents"));
                None
            })
            .unwrap_or_default();
        issues.extend(fields.keys().map(|&name| Issue::Unsupported(name.into())));
        if let (Some(build), Some(gear)) = (build, gear) {
            if let Err(e) = build.static_priority(race, &gear.stats, gear.full_plate, gear.weapons)
            {
                issues.push(Issue::Mechanics(e));
            }
            if issues.is_empty() {
                return Ok(StaticProfile {
                    build,
                    branch,
                    race,
                    gear,
                    omnium,
                });
            }
        }
        Err(issues)
    }
}

impl StaticProfile {
    pub fn branch(&self) -> Branch {
        self.branch
    }
    pub fn entries(&self) -> usize {
        self.build.0.len()
    }
    pub fn excluded_omnium(&self) -> &[(u32, u8)] {
        &self.omnium
    }
    pub fn candidate(&self) -> Candidate<'_> {
        Candidate {
            build: &self.build,
            race: self.race,
            items: &self.gear.stats,
            full_plate: self.gear.full_plate,
            weapons: self.gear.weapons,
            target: if self.build.level() == 81 {
                Armor::RAID_81
            } else {
                Armor::RAID_90
            }
            .into(),
            resolution: Resolution {
                rage: Grid::Exact,
                weapon_bins: 1,
            },
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const HERO: &str = include_str!("../../fury-poc/hero.simc");
    fn errors(source: &str) -> Vec<Issue> {
        Control::Elkardia
            .load_static(source)
            .err()
            .expect("bad data admitted")
    }
    #[test]
    fn report_independent_blockers_in_one_pass() {
        let changed = HERO
            .replace("blood_elf", "orc")
            .replace("level=81\n", "level=82\n")
            .replace("spec=fury", "spec=arms")
            .replace("head=", "wrong_slot=")
            .replace("drop_level=80", "drop_level=72");
        let text = format!("{changed}\nwarrior=Fury81\nrole=tank\nposition=front\nsource=external\ninvalid\nactions+=/attack\ngear_strength=999\ndps=1\nomnium_talents=112281\n");
        let issues = errors(&text);
        for expected in [
            Issue::Duplicate("warrior".into()),
            Issue::Missing("head"),
            Issue::Syntax(HERO.lines().count() + 5 + usize::from(HERO.ends_with('\n'))),
        ] {
            assert!(issues.contains(&expected), "{issues:?}");
        }
        for field in [
            "race",
            "level",
            "spec",
            "role",
            "position",
            "source",
            "feet",
            "off_hand",
            "omnium_talents",
        ] {
            assert!(issues.contains(&Issue::Mismatch(field)), "{issues:?}");
        }
        for field in ["actions+", "gear_strength", "wrong_slot", "dps"] {
            assert!(issues.contains(&Issue::Unsupported(field.to_owned())));
        }
    }

    #[test]
    fn every_required_field_is_checked_even_on_a_named_character() {
        for line in HERO.lines() {
            let (field, _) = line.split_once('=').unwrap();
            let missing = HERO.replacen(line, "", 1);
            assert_eq!(errors(&missing), [Issue::Missing(field)]);
            assert_eq!(
                errors(&format!("{HERO}\n{line}")),
                [Issue::Duplicate(field.into())]
            );
            if field != "talents" {
                assert_eq!(
                    errors(&HERO.replacen(line, &format!("{line}1"), 1)),
                    [Issue::Mismatch(field)]
                );
            }
        }
        assert_eq!(
            errors(&HERO.replace("CgEAS", "CgEAT")),
            [Issue::Talents(PinError::TreeMismatch)]
        );
        let alternate = format!("{}{}", &ELKARDIA[..26], &MID[26..]);
        assert_eq!(
            errors(&HERO.replace(ELKARDIA, &alternate)),
            [Issue::UnverifiedPath]
        );
    }

    #[test]
    fn preserve_ranks_hands_and_exclusions() {
        let text = format!("{HERO}\nomnium_talents=136822/136823:1");
        let p = Control::Elkardia.load_static(&text).unwrap();
        assert_eq!(p.branch(), Branch::Thane);
        assert_eq!(p.excluded_omnium(), [(136822, 1), (136823, 1)]);
        assert_eq!(p.entries(), 70);
        let c = p.candidate();
        let base = loadout::decode(72, ELKARDIA).unwrap();
        let talents = |v: &crate::Selected| (v.talent().entry, v.rank());
        assert!(c.build.0.iter().map(talents).eq(base
            .active
            .iter()
            .filter(|s| s.talent().tree != 4)
            .map(talents)));
        assert_eq!(
            (c.race, c.build.level(), c.full_plate),
            ("blood_elf", 81, true)
        );
        assert_eq!(c.weapons.map(|w| w.min), [54., 52.]);
        assert_eq!(c.items[0].ratings, [327., 208., 236., 31.]);
        for bad in ["136822/136822", "136822:0", "112281", "136823:99"] {
            assert_eq!(
                errors(&format!("{HERO}\nomnium_talents={bad}")),
                [Issue::Mismatch("omnium_talents")]
            );
        }
    }
}
