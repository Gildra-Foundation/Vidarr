//! Level-90 Slayer controls. Preserve the equipped stats and both weapons.
//! Omit unsupported talents explicitly, Omnium runes and item effects.
use retail_formulas::{
    armor::Armor,
    fury::{
        equipped::ItemStats,
        rotation::{
            hybrid::{Candidate, Forecast},
            Grid, Resolution,
        },
        Fury,
    },
    loadout::from_profile,
    stock::{self, Weapon},
    SLOT_NAMES,
};

const CONTROLS: [&[u32]; 5] = [&[117385], &[134032], &[136735], &[112271], &[137472]];
const BLADE_CONTROLS: [&[u32]; 6] = [
    &[112284, 117383], // Bladestorm and Culling Cyclone
    &[117383],         // Culling Cyclone
    &[117385],         // Imminent Demise
    &[117417],         // Unrelenting Onslaught
    &[117407],         // Overwhelming Blades
    &[112198, 118850], // Storm Bolt and Honed Reflexes
];

const OMIT: [u32; 12] = [
    112224, 112267, 112275, 112284, 117383, 117406, 117407, 117417, 123770, 136074, 136076, 136449,
];
// Bladestorm, Culling Cyclone, Overwhelming Blades and Unrelenting Onslaught.
const BLADE: [u32; 4] = [112284, 117383, 117407, 117417];
// Remove Reap, Unhinged and Opportunist one at a time in this order.
const VERIFY_EXTRAS: [u32; 3] = [117406, 136074, 123770];
const HASTE: [u32; 5] = [112224, 112267, 112275, 136076, 136449];

#[allow(dead_code)]
pub const UNHINGED_FIELDS: &str =
    "\tunhinged_dps\tunhinged_bt\tunhinged_bb\tunhinged_crits\tunhinged_rage";

#[allow(dead_code)]
pub fn unhinged_metrics(r: &Forecast) -> [f64; 5] {
    [
        r.unhinged_dps,
        r.unhinged_bt,
        r.unhinged_bb,
        r.unhinged_crits,
        r.unhinged_rage,
    ]
}

pub struct Profile {
    pub included: Vec<u32>,
    pub omitted: Vec<u32>,
    pub omnium: Vec<u32>,
    pub(super) entries: Vec<(u32, u8)>,
    build: Fury,
    race: &'static str,
    items: [ItemStats; 1],
    full_plate: bool,
    weapons: [&'static Weapon; 2],
}

impl Profile {
    pub fn candidate(&self) -> Candidate<'_> {
        Candidate {
            build: &self.build,
            race: self.race,
            items: &self.items,
            full_plate: self.full_plate,
            weapons: self.weapons,
            target: Armor::RAID_90.into(),
            resolution: Resolution {
                rage: Grid::Exact,
                weapon_bins: 1,
            },
        }
    }

    /// Substitute alternatives in the same choice nodes without changing ranks.
    #[allow(dead_code)]
    pub(super) fn choices(&self, changes: &[(u32, u32)]) -> Self {
        let mut entries = self.entries.clone();
        for &(from, to) in changes {
            let [old, new] = [from, to].map(|id| retail_formulas::talent(id).unwrap());
            assert!(old.choice && new.choice && old.node == new.node);
            entries.iter_mut().find(|e| e.0 == from).unwrap().0 = to;
        }
        let mut included: Vec<_> = entries.iter().map(|e| e.0).collect();
        included.sort_unstable();
        Self {
            included,
            omitted: self.omitted.clone(),
            omnium: self.omnium.clone(),
            build: Fury::new(&entries).unwrap(),
            entries,
            ..*self
        }
    }

    pub fn omission(&self, base: &Self) -> String {
        let label = self
            .omitted
            .iter()
            .filter(|id| !base.omitted.contains(id))
            .map(u32::to_string)
            .collect::<Vec<_>>()
            .join(",");
        if label.is_empty() {
            "0".to_owned()
        } else {
            label
        }
    }

    /// Remove active entries together while keeping every other original rank.
    fn without(&self, omit: &[u32]) -> Self {
        let mut entries = self.entries.clone();
        entries.retain(|(id, _)| !omit.contains(id));
        assert_eq!(entries.len() + omit.len(), self.entries.len());
        let mut included = self.included.clone();
        included.retain(|id| !omit.contains(id));
        let mut omitted = self.omitted.clone();
        omitted.extend_from_slice(omit);
        omitted.sort_unstable();
        Self {
            included,
            omitted,
            omnium: self.omnium.clone(),
            build: Fury::new(&entries).unwrap(),
            entries,
            ..*self
        }
    }
}

pub fn controls(index: usize, blade: bool) -> Vec<Profile> {
    let mut profiles = vec![profile(index, blade)];
    let controls: &[&[u32]] = if blade { &BLADE_CONTROLS } else { &CONTROLS };
    for omit in controls {
        profiles.push(profiles[0].without(omit));
    }
    profiles
}

// The original verification adds only Reap. The larger trial adds both
// Unhinged and Opportunist. Each remains active when its partner is omitted.
#[allow(dead_code)]
pub fn reap_controls(index: usize, unhinged: bool) -> Vec<Profile> {
    let extra = if unhinged {
        &VERIFY_EXTRAS[..]
    } else {
        &VERIFY_EXTRAS[..1]
    };
    variations(load(index, true, extra), extra)
}

fn variations(base: Profile, extra: &[u32]) -> Vec<Profile> {
    let mut profiles = vec![base];
    for omit in BLADE_CONTROLS
        .into_iter()
        .chain(extra.iter().map(std::slice::from_ref))
    {
        profiles.push(profiles[0].without(omit));
    }
    profiles
}

#[allow(dead_code)]
pub fn unhinged_profile(index: usize) -> Profile {
    load(index, true, &VERIFY_EXTRAS)
}

/// The original 75-entry profile, preserving all selected ranks.
#[allow(dead_code)]
pub(super) fn speed_profile(index: usize) -> Profile {
    load(
        index,
        true,
        &[VERIFY_EXTRAS.as_slice(), HASTE.as_slice()].concat(),
    )
}

/// Same first ten labels as the Unhinged trial, then individual speed
/// omissions and the prior 70-entry build on the new clock.
#[allow(dead_code)]
pub fn speed_controls(index: usize) -> Vec<Profile> {
    let mut profiles = variations(speed_profile(index), &VERIFY_EXTRAS);
    for omit in HASTE
        .iter()
        .map(std::slice::from_ref)
        .chain([HASTE.as_slice()])
    {
        profiles.push(profiles[0].without(omit));
    }
    profiles
}

pub fn profile(index: usize, blade: bool) -> Profile {
    load(index, blade, &[])
}

fn load(index: usize, blade: bool, extra: &[u32]) -> Profile {
    let text = match index {
        1 => include_str!("../../../fury-poc/inputs/MID1.simc"),
        2 => include_str!("../../../fury-poc/inputs/MID2.simc"),
        _ => panic!("expected MID profile 1 or 2"),
    };
    let field = |key: &str| {
        text.lines()
            .filter_map(|line| line.split_once('='))
            .find(|&(name, _)| name == key)
            .unwrap()
            .1
    };
    assert_eq!(field("level"), "90");
    assert_eq!(field("spec"), "fury");
    let selected = from_profile(72, text).unwrap();
    let excluded: Vec<_> = OMIT
        .into_iter()
        .filter(|id| !blade || !BLADE.contains(id))
        .filter(|id| !extra.contains(id))
        .collect();
    let mut entries = Vec::new();
    let mut omitted = Vec::new();
    let mut omnium = Vec::new();
    for selection in selected.active {
        let talent = selection.talent();
        let id = talent.entry;
        match talent.tree {
            1..=3 if excluded.contains(&id) => omitted.push(id),
            1..=3 => entries.push((id, selection.rank())),
            4 => assert_eq!(talent.hero, 60, "expected Slayer"),
            6 => omnium.push(id),
            _ => panic!("unexpected tree for entry {id}"),
        }
    }
    omitted.sort_unstable();
    omnium.sort_unstable();
    assert_eq!(omitted, excluded);
    assert_eq!(entries.len(), (if blade { 67 } else { 63 }) + extra.len());
    assert_eq!(omnium.len(), if index == 1 { 0 } else { 5 });
    let mut included: Vec<_> = entries.iter().map(|&(id, _)| id).collect();
    included.sort_unstable();
    if blade {
        assert!(BLADE.iter().all(|id| included.contains(id)));
    }
    assert!(extra.iter().all(|id| included.contains(id)));

    let stock = stock::profile(field("warrior").trim_matches('"')).unwrap();
    assert_eq!(stock.spec, 72);
    let gear = stock.gear().unwrap();
    assert_eq!(stock.items.len(), SLOT_NAMES.len());
    for item in gear.items() {
        assert_eq!(item.encoded, field(SLOT_NAMES[item.slot]), "stale gear");
    }
    let stats = gear.totals();
    let ratings = gear.ratings();
    let items = [ItemStats {
        strength: stats[0].into(),
        ratings: [
            ratings.crit,
            ratings.haste,
            ratings.mastery,
            ratings.versatility,
        ],
        armor: stats[36].into(),
        bonus_armor: stats[37].into(),
    }];
    let full_plate = gear
        .items()
        .filter(|item| matches!(item.slot, 0 | 2 | 4..=9))
        .all(|item| (item.class, item.subclass) == (4, 4));
    Profile {
        included,
        omitted,
        omnium,
        build: Fury::new(&entries).unwrap(),
        entries,
        race: field("race"),
        items,
        full_plate,
        weapons: [14usize, 15].map(|slot| stock.items[slot].weapon.as_ref().unwrap()),
    }
}
