//! Resolve one M70 actor before enumerating purchases. These are stat-only
//! controls. The returned actor excludes all gear effects, set activations
//! and Omnium. Never use a matching character name as a variant identifier.
use super::{
    analytical::Failure,
    elkardia,
    equipped::ItemStats,
    priority::Branch,
    rotation::{hybrid::Candidate, Grid, Resolution},
    tree, Fury,
};
use crate::{
    armor::Armor,
    loadout::{self, PinError},
    stock::{self, Weapon},
    Error, SLOT_NAMES,
};
use std::collections::BTreeMap;

mod input;
pub use input::{Piece, ProfileInput};

/// Canonical M70 race names and mask IDs for the admitted Fury profiles.
/// Generic Pandaren has no faction. Equipment must cover all three IDs.
pub const RACES: [(&str, u8); 23] = [
    ("human", 1),
    ("orc", 2),
    ("dwarf", 3),
    ("night_elf", 4),
    ("tauren", 6),
    ("gnome", 7),
    ("troll", 8),
    ("goblin", 9),
    ("blood_elf", 10),
    ("draenei", 11),
    ("dark_iron_dwarf", 12),
    ("maghar_orc", 14),
    ("dracthyr_horde", 16),
    ("dracthyr_alliance", 17),
    ("haranir_horde", 20),
    ("haranir_alliance", 21),
    ("worgen", 22),
    ("pandaren", 24),
    ("pandaren_alliance", 25),
    ("pandaren_horde", 26),
    ("nightborne", 27),
    ("highmountain_tauren", 28),
    ("kul_tiran", 32),
];

fn race_record(race: &str) -> Option<(&'static str, u8)> {
    RACES.into_iter().find(|&(key, _)| key == race)
}

pub(super) const ELUNE_DAY: &str = "night_elf_day";
pub(super) const ELUNE_NIGHT: &str = "night_elf_night";

/// Physical M70 identity used for item masks, independent of ambient effects.
pub fn equipment_race(race: &str) -> &str {
    match race {
        ELUNE_DAY | ELUNE_NIGHT => "night_elf",
        _ => race,
    }
}

pub fn race_id(race: &str) -> Option<u8> {
    race_record(equipment_race(race)).map(|(_, id)| id)
}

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
    Path(tree::Invalid),
    Mechanics(Failure),
    StaticData(Error),
}

pub struct StaticProfile {
    character: Character,
    gear: Gear,
}

struct Character {
    build: Fury,
    branch: Branch,
    spent: tree::Points,
    race: &'static str,
    omnium: Vec<(u32, u8)>,
}

// Keep unchanged control weapons at their original addresses. A replacement
// or a hand from an independent profile belongs to that profile alone.
enum Hand {
    Borrowed(&'static Weapon),
    Owned(Weapon),
}

impl Hand {
    fn weapon(&self) -> &Weapon {
        match self {
            Self::Borrowed(w) => w,
            Self::Owned(w) => w,
        }
    }
}

struct Gear {
    // Strength, armor, four ratings, bonus armor. Preserve the last
    // column even though incoming ordinary pieces cannot grant it.
    allocations: [Option<[u32; 7]>; 16],
    stats: [ItemStats; 1],
    full_plate: bool,
    weapons: [Hand; 2],
}

impl Gear {
    fn resolve(control: Control) -> Result<(Self, [&'static str; 16]), Error> {
        if control == Control::Elkardia {
            // The original actor and the stock export use different slot orders.
            let mut rows = [""; 16];
            let mut allocations = [None; 16];
            for (row, stats) in elkardia::SLOTS {
                let (slot, encoded) = row.split_once('=').ok_or(Error::Entry)?;
                let i = SLOT_NAMES
                    .iter()
                    .position(|&s| s == slot)
                    .ok_or(Error::Entry)?;
                rows[i] = encoded;
                let [s, a, c, h, m, v] = stats.map(u32::from);
                allocations[i] = Some([s, a, c, h, m, v, 0]);
            }
            if rows.contains(&"") {
                return Err(Error::Entry);
            }
            return Ok((
                Self {
                    allocations,
                    stats: elkardia::GEAR,
                    full_plate: true,
                    weapons: [
                        Hand::Borrowed(&elkardia::MAIN),
                        Hand::Borrowed(&elkardia::OFF),
                    ],
                },
                rows,
            ));
        }
        let stock = stock::profile(control.name())
            .filter(|s| s.spec == 72 && s.items.len() == 16)
            .ok_or(Error::Entry)?;
        let gear = stock.gear()?;
        let totals = gear.totals();
        let ratings = gear.ratings();
        let weapon = |i: usize| stock.items[i].weapon.as_ref().ok_or(Error::Entry);
        Ok((
            Self {
                allocations: std::array::from_fn(|i| {
                    let v = &stock.items[i].stats;
                    let stats = [0, 36, 27, 28, 29, 30, 37].map(|column| v[column]);
                    stats
                        .iter()
                        .all(|&x| x >= 0)
                        .then(|| stats.map(|x| x as u32))
                }),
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
                weapons: [Hand::Borrowed(weapon(14)?), Hand::Borrowed(weapon(15)?)],
            },
            std::array::from_fn(|i| stock.items[i].encoded),
        ))
    }
}

impl Control {
    fn name(self) -> &'static str {
        match self {
            Self::Elkardia => "Fury81",
            Self::Mid1 => "MID1_Warrior_Fury",
            Self::Mid2 => "MID2_Warrior_Fury",
        }
    }

    /// Dispatch to the pinned control only. The caller must still check
    /// the complete profile, including every equipped variant, with load_static.
    pub fn identify(source: &str) -> Option<Self> {
        let mut names = source.lines().filter_map(|line| {
            let (field, value) = line.split('#').next()?.split_once('=')?;
            (field.trim() == "warrior").then(|| value.trim())
        });
        let name = names.next()?;
        if names.next().is_some() {
            return None;
        }
        let name = name
            .strip_prefix('"')
            .and_then(|v| v.strip_suffix('"'))
            .unwrap_or(name);
        Self::named(name)
    }

    fn named(name: &str) -> Option<Self> {
        [Self::Elkardia, Self::Mid1, Self::Mid2]
            .into_iter()
            .find(|c| c.name() == name)
    }

    /// Talent legality is independent of the combination of mechanics
    /// available to this solver. Fail on either issue before any scoring.
    fn build(encoded: &str, level: u8) -> Result<(Fury, Branch, tree::Points), Issue> {
        let checked = tree::decode(encoded, level).map_err(|why| match why {
            tree::Invalid::Encoding(e) => Issue::Talents(e),
            other => Issue::Path(other),
        })?;
        let branch = match checked.hero {
            60 => Branch::Slayer,
            61 => Branch::Thane,
            _ => return Err(Issue::Path(tree::Invalid::Selector)),
        };
        let mut entries = Vec::new();
        for choice in checked.selected.active {
            let t = choice.talent();
            match t.tree {
                1..=3 => entries.push((t.entry, choice.rank())),
                4 => (),
                _ => return Err(Issue::StaticData(Error::Entry)),
            }
        }
        let build = Fury::at_level(&entries, level).map_err(Issue::StaticData)?;
        build
            .check_variable_talents(branch)
            .map_err(Issue::Mechanics)?;
        Ok((build, branch, checked.spent))
    }

    /// M70 with Charge, behind a single raid target. Optional role and
    /// position fields may only confirm these conditions. No overrides.
    pub fn load_static(self, source: &str) -> Result<StaticProfile, Vec<Issue>> {
        ProfileInput::parse(source, Some(self), false)?
            .resolve(|_, _| None)
            .map_err(|why| vec![why])
    }

    /// Keep mismatched gear rows unresolved until the caller can validate
    /// the exact physical variants against the character and the slot.
    pub fn prepare_profile(self, source: &str) -> Result<ProfileInput, Vec<Issue>> {
        ProfileInput::parse(source, Some(self), true)
    }
}

fn independent_identity(
    fields: &mut BTreeMap<&str, &str>,
    issues: &mut Vec<Issue>,
) -> Option<(u8, &'static str)> {
    match fields.remove("warrior") {
        None => issues.push(Issue::Missing("warrior")),
        Some(text) => {
            let name = text
                .strip_prefix('"')
                .and_then(|s| s.strip_suffix('"'))
                .unwrap_or(text);
            if name.trim().is_empty()
                || name.trim() != name
                || name.contains(['"', '='])
                || name.chars().any(char::is_control)
                || Control::named(name).is_some()
            {
                issues.push(Issue::Mismatch("warrior"));
            }
        }
    }
    let level = match fields.remove("level") {
        Some("81") => Some(81),
        Some("90") => Some(90),
        Some(_) => {
            issues.push(Issue::Mismatch("level"));
            None
        }
        None => {
            issues.push(Issue::Missing("level"));
            None
        }
    };
    let race = match fields.remove("race") {
        Some("night_elf") => match fields.remove("time_of_day") {
            Some("day") => Some(ELUNE_DAY),
            Some("night") => Some(ELUNE_NIGHT),
            Some(_) => {
                issues.push(Issue::Mismatch("time_of_day"));
                None
            }
            None => {
                issues.push(Issue::Missing("time_of_day"));
                None
            }
        },
        Some(text) => race_record(text).map(|(name, _)| name).or_else(|| {
            issues.push(Issue::Mismatch("race"));
            None
        }),
        None => {
            issues.push(Issue::Missing("race"));
            None
        }
    };
    level.zip(race)
}

impl ProfileInput {
    /// Build a stat-only Fury profile from explicitly supplied equipment.
    /// No row is borrowed from a named control. All 16 slots must appear.
    /// Neck, back, fingers and trinkets may explicitly say "empty".
    /// Every other value must be verified by the importer through resolve.
    /// For race=night_elf require time_of_day=day or time_of_day=night.
    /// Only the resulting actor's combat identity carries this suffix.
    /// Target type is fixed to Humanoid. Reject all target overrides.
    pub fn parse_independent(source: &str) -> Result<Self, Vec<Issue>> {
        Self::parse(source, None, true)
    }

    fn parse(
        source: &str,
        control: Option<Control>,
        allow_changes: bool,
    ) -> Result<Self, Vec<Issue>> {
        let mut pending = Vec::new();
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

        let identity = match control {
            Some(Control::Elkardia) => Some((elkardia::LEVEL, elkardia::RACE)),
            Some(Control::Mid1) => Some((90, "pandaren")),
            Some(Control::Mid2) => Some((90, "dwarf")),
            None => independent_identity(&mut fields, &mut issues),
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
        if let (Some(control), Some((level, race))) = (control, identity) {
            check("warrior", control.name(), true);
            check("level", &level.to_string(), true);
            check("race", race, true);
        }
        check("spec", "fury", true);
        check("role", "attack", false);
        check("position", "back", false);
        check("source", "default", false);
        let pinned = control.map(Gear::resolve).transpose().unwrap_or_else(|e| {
            issues.push(Issue::StaticData(e));
            None
        });
        for (i, key) in SLOT_NAMES.into_iter().enumerate() {
            match fields.remove(key) {
                None => issues.push(Issue::Missing(key)),
                Some(actual) if pinned.as_ref().is_some_and(|(_, rows)| rows[i] == actual) => (),
                Some("empty") if control.is_none() => {
                    if !matches!(
                        key,
                        "neck" | "back" | "finger1" | "finger2" | "trinket1" | "trinket2"
                    ) {
                        issues.push(Issue::Mismatch(key))
                    }
                }
                Some(actual) if allow_changes => pending.push((key, actual.to_owned())),
                Some(_) => issues.push(Issue::Mismatch(key)),
            }
        }
        let build = match fields.remove("talents") {
            Some(s) => identity.and_then(|(level, race)| {
                Control::build(s, level)
                    .map(|build| (build, race))
                    .map_err(|e| issues.push(e))
                    .ok()
            }),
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
        if let Some(((build, branch, spent), race)) = build {
            let previous = pinned.map(|(gear, _)| gear);
            if let Some(gear) = &previous {
                if let Err(e) = build.static_priority(
                    race,
                    &gear.stats,
                    gear.full_plate,
                    gear.weapons.each_ref().map(Hand::weapon),
                ) {
                    issues.push(Issue::Mechanics(e));
                }
            }
            if issues.is_empty() {
                return Ok(Self {
                    pending,
                    previous,
                    character: Character {
                        build,
                        branch,
                        spent,
                        race,
                        omnium,
                    },
                });
            }
        }
        Err(issues)
    }
}

impl StaticProfile {
    /// Resolve named slots in the same order used for profile validation.
    pub(super) fn plain_slot(&self, name: &str) -> Option<[u32; 6]> {
        let [s, a, c, h, m, v, b] =
            self.gear.allocations[SLOT_NAMES.iter().position(|&s| s == name)?]?;
        (b == 0).then_some([s, a, c, h, m, v])
    }

    pub fn spent(&self) -> tree::Points {
        self.character.spent
    }
    pub fn branch(&self) -> Branch {
        self.character.branch
    }
    pub fn entries(&self) -> usize {
        self.character.build.0.len()
    }
    pub fn excluded_omnium(&self) -> &[(u32, u8)] {
        &self.character.omnium
    }
    pub fn candidate(&self) -> Candidate<'_> {
        Candidate {
            build: &self.character.build,
            race: self.character.race,
            items: &self.gear.stats,
            full_plate: self.gear.full_plate,
            weapons: self.gear.weapons.each_ref().map(Hand::weapon),
            target: if self.character.build.level() == 81 {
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
mod independent;

#[cfg(test)]
mod tests {
    use super::tree::{ELKARDIA, MID};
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
        assert!(matches!(
            errors(&HERO.replace(ELKARDIA, &alternate)).as_slice(),
            [Issue::Path(tree::Invalid::Budget { .. })]
        ));
    }

    #[test]
    fn preserve_ranks_hands_and_exclusions() {
        let text = format!("{HERO}\nomnium_talents=136822/136823:1");
        let p = Control::Elkardia.load_static(&text).unwrap();
        assert_eq!(p.branch(), Branch::Thane);
        assert_eq!(p.excluded_omnium(), [(136822, 1), (136823, 1)]);
        assert_eq!(p.entries(), 68);
        let c = p.candidate();
        let base = tree::decode(ELKARDIA, 81).unwrap().selected;
        assert_eq!(c.build.berserker_rank(), Ok(1));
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
