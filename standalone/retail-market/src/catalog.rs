//! One trusted auction catalog for the supported Fury profiles.
//! Check both DB2 versions before admitting a physical item to any slot.
use crate::snapshot::{self, Auction, Receipt};
use flate2::read::MultiGzDecoder;
use serde::{de::DeserializeOwned, Deserialize};
use sha2::{Digest, Sha256};
use std::{collections::HashMap, fs::File, path::Path};

const VERSIONS: [&str; 2] = ["12.1.0.69587", "12.1.5.70783"];
const FIELDS: [&str; 14] = [
    "AllowableClass",
    "AllowableRaces_0",
    "AllowableRaces_1",
    "RequiredSkill",
    "RequiredSkillRank",
    "RequiredAbility",
    "MinFactionID",
    "RequiredHoliday",
    "Flags_0",
    "Flags_1",
    "LimitCategory",
    "ItemSet",
    "ExpansionID",
    "InventoryType",
];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Eligible {
    pub kind: [u32; 3],
    /// In gear-core wire order, NOT profile text order.
    pub slots: u16,
    pub limited: bool,
    pub set: bool,
}

/// Race controls eligibility and level controls variant allocation. The first
/// three indices remain the original controls in archived audit order.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash, Debug)]
#[repr(u8)]
pub enum Wearer {
    BloodElf81,
    Pandaren90,
    Dwarf90,
    Human81,
    Tauren81,
    Goblin81,
    Worgen81,
    HighmountainTauren81,
    Draenei81,
    DracthyrHorde81,
    DracthyrAlliance81,
    PandarenAlliance81,
    PandarenHorde81,
    KulTiran81,
    NightElf81,
    Gnome81,
    Orc81,
    Troll81,
    DarkIronDwarf81,
    MagharOrc81,
    BloodElf90,
    Pandaren81,
    Dwarf81,
    Human90,
    Tauren90,
    Goblin90,
    Worgen90,
    HighmountainTauren90,
    Draenei90,
    DracthyrHorde90,
    DracthyrAlliance90,
    PandarenAlliance90,
    PandarenHorde90,
    KulTiran90,
    NightElf90,
    Gnome90,
    Orc90,
    Troll90,
    DarkIronDwarf90,
    MagharOrc90,
}

// The two halves of SUPPORTED differ only in level. The wire rule below
// never uses a drop level in place of the exact variant's required level.
// These are the M70 race ID and faction (1 Horde, 2 Alliance, 0 unknown).
const RACES: [(&str, u8, u8); 20] = [
    ("blood_elf", 10, 1),
    ("pandaren", 24, 0),
    ("dwarf", 3, 2),
    ("human", 1, 2),
    ("tauren", 6, 1),
    ("goblin", 9, 1),
    ("worgen", 22, 2),
    ("highmountain_tauren", 28, 1),
    ("draenei", 11, 2),
    ("dracthyr_horde", 16, 1),
    ("dracthyr_alliance", 17, 2),
    ("pandaren_alliance", 25, 2),
    ("pandaren_horde", 26, 1),
    ("kul_tiran", 32, 2),
    ("night_elf", 4, 2),
    ("gnome", 7, 2),
    ("orc", 2, 1),
    ("troll", 8, 1),
    // Both pinned ItemSparse catalogs use compact race bits 11 and 13.
    // ChrRaces IDs 34 and 36 would address unrelated bits in that field.
    ("dark_iron_dwarf", 12, 2),
    ("maghar_orc", 14, 1),
];

impl Wearer {
    /// Legacy control order for collect_all and its archived reports.
    pub const ALL: [Self; 3] = [Self::BloodElf81, Self::Pandaren90, Self::Dwarf90];
    pub const SUPPORTED: [Self; RACES.len() * 2] = [
        Self::BloodElf81,
        Self::Pandaren90,
        Self::Dwarf90,
        Self::Human81,
        Self::Tauren81,
        Self::Goblin81,
        Self::Worgen81,
        Self::HighmountainTauren81,
        Self::Draenei81,
        Self::DracthyrHorde81,
        Self::DracthyrAlliance81,
        Self::PandarenAlliance81,
        Self::PandarenHorde81,
        Self::KulTiran81,
        Self::NightElf81,
        Self::Gnome81,
        Self::Orc81,
        Self::Troll81,
        Self::DarkIronDwarf81,
        Self::MagharOrc81,
        Self::BloodElf90,
        Self::Pandaren81,
        Self::Dwarf81,
        Self::Human90,
        Self::Tauren90,
        Self::Goblin90,
        Self::Worgen90,
        Self::HighmountainTauren90,
        Self::Draenei90,
        Self::DracthyrHorde90,
        Self::DracthyrAlliance90,
        Self::PandarenAlliance90,
        Self::PandarenHorde90,
        Self::KulTiran90,
        Self::NightElf90,
        Self::Gnome90,
        Self::Orc90,
        Self::Troll90,
        Self::DarkIronDwarf90,
        Self::MagharOrc90,
    ];

    pub const fn index(self) -> usize {
        self as usize
    }

    const fn race_index(self) -> usize {
        self.index() % RACES.len()
    }

    pub const fn race(self) -> &'static str {
        RACES[self.race_index()].0
    }

    pub const fn level(self) -> u8 {
        match self {
            Self::BloodElf81
            | Self::Pandaren81
            | Self::Dwarf81
            | Self::Human81
            | Self::Tauren81
            | Self::Goblin81
            | Self::Worgen81
            | Self::HighmountainTauren81
            | Self::Draenei81
            | Self::DracthyrHorde81
            | Self::DracthyrAlliance81
            | Self::PandarenAlliance81
            | Self::PandarenHorde81
            | Self::KulTiran81
            | Self::NightElf81
            | Self::Gnome81
            | Self::Orc81
            | Self::Troll81
            | Self::DarkIronDwarf81
            | Self::MagharOrc81 => 81,
            Self::BloodElf90
            | Self::Pandaren90
            | Self::Dwarf90
            | Self::Human90
            | Self::Tauren90
            | Self::Goblin90
            | Self::Worgen90
            | Self::HighmountainTauren90
            | Self::Draenei90
            | Self::DracthyrHorde90
            | Self::DracthyrAlliance90
            | Self::PandarenAlliance90
            | Self::PandarenHorde90
            | Self::KulTiran90
            | Self::NightElf90
            | Self::Gnome90
            | Self::Orc90
            | Self::Troll90
            | Self::DarkIronDwarf90
            | Self::MagharOrc90 => 90,
        }
    }

    pub fn from_profile(
        actor: &retail_formulas::fury::profile::StaticProfile,
    ) -> Result<Self, String> {
        let c = actor.candidate();
        Self::for_identity(c.race, c.build.level())
    }

    pub fn for_identity(race: &str, level: u8) -> Result<Self, String> {
        let race = retail_formulas::fury::profile::equipment_race(race);
        Self::SUPPORTED
            .into_iter()
            .find(|w| w.race() == race && w.level() == level)
            .ok_or_else(|| "unsupported wearer".into())
    }
}

pub type Decision = std::result::Result<Eligible, &'static str>;

// Adapt the existing Retail wire functions without importing the web scorer.
#[allow(dead_code)]
#[path = "../../../packages/gear-core/mid2_sets.rs"]
mod mid2_sets;
#[allow(dead_code)]
#[path = "../../../packages/gear-core/retail_equip.rs"]
mod retail_equip;

type Result<T, E = ()> = std::result::Result<T, E>;
fn integer(x: f64) -> Result<u64> {
    let n = x as u64;
    (n < (1 << 53) && n as f64 == x).then_some(n).ok_or(())
}
fn index(x: f64) -> Result<usize> {
    integer(x)?.try_into().map_err(|_| ())
}

/// Store only one outcome for unrestricted items. Share the same decision
/// across both levels until the exact physical variant is resolved.
pub enum Rules {
    Common(Decision),
    Different(Box<[Decision; RACES.len()]>),
}

impl Rules {
    pub fn decision(&self, wearer: Wearer) -> Decision {
        match self {
            Self::Common(value) => *value,
            Self::Different(values) => values[wearer.race_index()],
        }
    }

    pub(crate) fn all(&self) -> [Decision; 3] {
        Wearer::ALL.map(|w| self.decision(w))
    }
}

fn classify(kind: [u32; 3], fields: &[String; 14]) -> Result<Rules, &'static str> {
    let [class, sub, inv] = kind.map(f64::from);
    let mut slots = 0u16;
    let mut out = [0.; 6];
    for slot in 0..16 {
        retail_equip::admit(&[1., 72., slot as f64, class, sub, inv], &mut out)
            .map_err(|_| "invalid_kind")?;
        if out[0] == 0. {
            slots |= 1 << slot;
        }
    }
    if slots == 0 {
        return Err("wrong_slot");
    }
    let field = |i: usize| {
        fields[i]
            .parse::<u32>()
            .map(f64::from)
            .map_err(|_| "invalid_requirement")
    };
    if field(13)? != inv {
        return Err("inventory_conflict");
    }
    let data: Vec<f64> = fields[..3]
        .iter()
        .flat_map(|x| x.bytes().map(f64::from))
        .collect();
    // Check required level only after resolving the exact variant.
    // None of the controls proves a profession or a skill rank.
    let mut args = [
        fields[0].len() as f64,
        fields[1].len() as f64,
        1.,
        0., // Race
        field(3)?,
        field(4)?,
        0.,
        0.,
        0.,
        0.,
        field(5)?,
        field(6)?,
        field(7)?,
        field(9)?,
        0., // Faction
        0.,
        0., // Player level
    ];
    let item = Eligible {
        kind,
        slots,
        limited: field(10)? != 0.,
        set: field(11)? != 0.,
    };
    let unrestricted = args[13] as u32 & 3 == 0 && fields[1] == "-1" && fields[2] == "-1";
    let mut check = |race: f64, side: f64, wearer: Wearer| -> Decision {
        args[3] = race;
        args[14] = side;
        args[16] = f64::from(wearer.level());
        if retail_equip::restrictions(&data, &args, &mut out).map_err(|_| "invalid_requirement")?
            != 0
        {
            return Err(match out[0] as u8 {
                1 => "class",
                2 => "race",
                5 => "faction",
                _ => "unverified_requirement",
            });
        }
        Ok(item)
    };
    let first = check(10., 1., Wearer::BloodElf81);
    if unrestricted {
        return Ok(Rules::Common(first));
    }
    let decisions = std::array::from_fn(|i| {
        let wearer = Wearer::SUPPORTED[i];
        let (_, race, side) = RACES[i];
        match wearer {
            Wearer::BloodElf81 => first,
            Wearer::Pandaren90 => {
                // A generic Pandaren must pass all three race bits and may
                // not assume a faction. The race veto precedes skill/faction.
                let codes = [24., 25., 26.].map(|id| check(id, 0., wearer));
                if codes.contains(&Err("race")) {
                    Err("race")
                } else {
                    codes[0]
                }
            }
            _ => check(race.into(), side.into(), wearer),
        }
    });
    Ok(if decisions.iter().all(|d| *d == first) {
        Rules::Common(first)
    } else {
        Rules::Different(Box::new(decisions))
    })
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Records<T> {
    versions: [String; 2],
    sources: Vec<String>,
    #[serde(default)]
    fields: Option<[String; 14]>,
    items: HashMap<i32, [Option<T>; 2]>,
}

fn read<T: DeserializeOwned>(path: &Path, pin: &str) -> Result<T, String> {
    // The pinned catalogs peak at 66,549 B compressed and 1,991,376 B
    // decoded. Authenticate the smaller buffer before expanding anything.
    let file = File::open(path).map_err(|e| e.to_string())?;
    let bytes = snapshot::bounded(file, 128 << 10)?;
    if format!("{:x}", Sha256::digest(&bytes)) != pin {
        return Err(format!("catalog hash mismatch at {}", path.display()));
    }
    let raw = snapshot::bounded(MultiGzDecoder::new(bytes.as_slice()), 2 << 20)?;
    serde_json::from_slice(&raw).map_err(|e| format!("{}: {e}", path.display()))
}

pub struct Catalog {
    path: std::path::PathBuf,
    manifest: String,
    sources: Vec<String>,
    decisions: HashMap<i32, Rules>,
}

impl Catalog {
    pub fn load(root: &Path, name: &str) -> Result<Self, String> {
        let mut pins: HashMap<&str, [String; 3]> =
            serde_json::from_str(include_str!("../captures.json")).map_err(|e| e.to_string())?;
        let [manifest, classes, requirements] = pins.remove(name).ok_or("unknown capture")?;
        let path = root.join(name);
        let facts: Records<[u32; 3]> = read(&path.join("classes.json.gz"), &classes)?;
        let req: Records<[String; 14]> = read(&path.join("requirements.json.gz"), &requirements)?;
        if facts.versions != VERSIONS
            || req.versions != VERSIONS
            || facts.fields.is_some()
            || !req.fields.is_some_and(|fields| fields == FIELDS)
            || facts.sources != req.sources
        {
            return Err("catalog schema or provenance mismatch".into());
        }
        let decisions = facts
            .items
            .into_iter()
            .map(|(id, kinds)| {
                let rule = match (kinds, req.items.get(&id)) {
                    ([Some(x), Some(y)], _) if x == y && !matches!(x[0], 2 | 4) => {
                        Err("not_equipment")
                    }
                    ([Some(x), Some(y)], Some([Some(a), Some(b)])) if x == y && a == b => {
                        classify(x, a)
                    }
                    _ => Err("catalog_incomplete"),
                };
                (id, rule.unwrap_or_else(|e| Rules::Common(Err(e))))
            })
            .collect();
        Ok(Self {
            path,
            manifest,
            sources: facts.sources,
            decisions,
        })
    }

    /// Build a local accumulator. No consumer gets a result if the auction
    /// receipt and catalog do not cover the same ordered set of realms.
    pub fn collect<T>(
        &self,
        realm: u32,
        budget: u64,
        state: T,
        visit: impl FnMut(&mut T, Auction, Decision),
    ) -> Result<(Receipt, T), String> {
        self.collect_for(Wearer::BloodElf81, realm, budget, state, visit)
    }

    pub fn collect_for<T>(
        &self,
        wearer: Wearer,
        realm: u32,
        budget: u64,
        state: T,
        mut visit: impl FnMut(&mut T, Auction, Decision),
    ) -> Result<(Receipt, T), String> {
        self.collect_supported(realm, budget, state, |s, a, rules| {
            visit(s, a, rules.decision(wearer))
        })
    }

    /// One verified pass in Wearer::ALL order. The caller must still check
    /// the item variant and its level against the individual wearer.
    pub fn collect_all<T>(
        &self,
        realm: u32,
        budget: u64,
        state: T,
        mut visit: impl FnMut(&mut T, Auction, [Decision; 3]),
    ) -> Result<(Receipt, T), String> {
        self.collect_supported(realm, budget, state, |s, a, rules| visit(s, a, rules.all()))
    }

    /// Check only the requested wearers while reading a single archive.
    /// No per-lot array of repeated answers is needed.
    pub fn collect_supported<T>(
        &self,
        realm: u32,
        budget: u64,
        state: T,
        visit: impl FnMut(&mut T, Auction, &Rules),
    ) -> Result<(Receipt, T), String> {
        self.collect_with(realm, Some(budget), state, visit)
    }

    /// The original lot authenticates an independently owned copy. It can
    /// be bid-only or above every supported purchase budget.
    pub(crate) fn collect_owned<T>(
        &self,
        realm: u32,
        state: T,
        visit: impl FnMut(&mut T, Auction, &Rules),
    ) -> Result<(Receipt, T), String> {
        self.collect_with(realm, None, state, visit)
    }

    fn rules(&self, a: &Auction, budget: Option<u64>) -> &Rules {
        match (budget, a.buyout) {
            _ if a.item.is_pet() => &Rules::Common(Err("pet")),
            (Some(_), None) => &Rules::Common(Err("bid_only")),
            (Some(budget), Some(price)) if price > budget => &Rules::Common(Err("over_budget")),
            _ => self
                .decisions
                .get(&a.item.id)
                .unwrap_or(&Rules::Common(Err("catalog_missing"))),
        }
    }

    fn collect_with<T>(
        &self,
        realm: u32,
        budget: Option<u64>,
        mut state: T,
        mut visit: impl FnMut(&mut T, Auction, &Rules),
    ) -> Result<(Receipt, T), String> {
        let info = snapshot::read(&self.path, realm, &self.manifest, |a| {
            let rule = self.rules(&a, budget);
            visit(&mut state, a, rule);
        })?;
        if self.sources != info.sources {
            return Err("wrong realms for catalog".into());
        }
        Ok((info, state))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeMap;

    fn classify(kind: [u32; 3], fields: &[String; 14]) -> Decision {
        super::classify(kind, fields)?.all()[Wearer::BloodElf81.index()]
    }

    fn fields(inv: u32) -> [String; 14] {
        let mut f = std::array::from_fn(|_| "0".into());
        f[13] = inv.to_string();
        f
    }

    #[test]
    fn wire_slots_and_dual_wield_proficiencies() {
        for (i, inv) in [1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 11, 12, 12, 16, 13, 13]
            .into_iter()
            .enumerate()
        {
            let rule = if i >= 14 { [2, 7, inv] } else { [4, 4, inv] };
            let expected = match i {
                9 | 10 => 3 << 9,
                11 | 12 => 3 << 11,
                14 | 15 => 3 << 14,
                _ => 1 << i,
            };
            assert_eq!(classify(rule, &fields(inv)).unwrap().slots, expected);
        }
        for (kind, slots) in [
            ([4, 4, 20], 8),
            ([2, 8, 17], 3 << 14),
            ([2, 7, 21], 1 << 14),
            ([2, 7, 22], 1 << 15),
        ] {
            assert_eq!(classify(kind, &fields(kind[2])).unwrap().slots, slots);
        }
        for kind in [[4, 3, 1], [4, 6, 14], [2, 2, 15], [2, 7, 17]] {
            assert_eq!(classify(kind, &fields(kind[2])), Err("wrong_slot"));
        }
    }

    #[test]
    fn eligibility_matches_generated_class_race_and_faction_masks() {
        let mut seed = 0x65af092du32;
        for _ in 0..1024 {
            let mut next = || {
                seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
                seed
            };
            let [class, race, flags] = std::array::from_fn(|_| next());
            let mut f = fields(1);
            f[0] = (class as i32).to_string();
            f[1] = (race as i32).to_string();
            f[9] = flags.to_string();
            let reason = if class != 0 && class & 1 == 0 {
                Some("class")
            } else if race != 0 && race & 512 == 0 {
                Some("race")
            } else if flags & 2 != 0 {
                Some("faction")
            } else {
                None
            };
            let all = super::classify([4, 4, 1], &f).unwrap().all();
            assert_eq!(all[0].err(), reason);
            let panda = 7 << 23;
            for (decision, bits, denied) in [(all[1], panda, 3), (all[2], 4, 1)] {
                let reason = if class != 0 && class & 1 == 0 {
                    Some("class")
                } else if race != 0 && race & bits != bits {
                    Some("race")
                } else if flags & denied != 0 {
                    Some("faction")
                } else {
                    None
                };
                assert_eq!(decision.err(), reason);
            }
        }
        // Exhaust all relevant combinations, including the common-rule
        // shortcut and a nonzero high word with no permitted low races.
        let mut f = fields(1);
        for race in [-1, 0, 4, 512, i32::MAX]
            .into_iter()
            .chain((0..8).map(|p| (p << 23) | 1))
        {
            for high in [0, -1] {
                for flags in 0..4 {
                    f[1] = race.to_string();
                    f[2] = high.to_string();
                    f[9] = flags.to_string();
                    let all = super::classify([4, 4, 1], &f).unwrap().all();
                    for (i, bits, denied) in [(0, 512, 2), (1, 7 << 23, 3), (2, 4, 1)] {
                        let permitted = ((race == 0 && high == 0) || race & bits == bits)
                            && flags & denied == 0;
                        assert_eq!(all[i].is_ok(), permitted, "{i} {race} {high} {flags}");
                    }
                }
            }
        }
        for i in [3, 5, 6, 7] {
            let mut f = fields(1);
            f[i] = "1".into();
            assert_eq!(classify([4, 4, 1], &f), Err("unverified_requirement"));
        }
        let mut f = fields(1);
        f[10] = "9".into();
        f[11] = "1".into();
        let rule = classify([4, 4, 1], &f).unwrap();
        assert!(rule.limited && rule.set);
        assert_eq!(classify([4, 4, 5], &f), Err("inventory_conflict"));
    }

    const ROOT: &str = "../../apps/web/tests/auction/completion/fixtures";

    fn check_catalog_limits() {
        use flate2::{write::GzEncoder, Compression};
        use std::{fs, io::Read};
        let path = std::env::temp_dir().join(format!("vidarr-catalog-{}", std::process::id()));
        File::create_new(&path).unwrap().set_len(131_073).unwrap();
        assert_eq!(
            read::<()>(&path, "").unwrap_err(),
            "archive exceeds 131072 bytes"
        );
        let mut out = GzEncoder::new(Vec::new(), Compression::fast());
        std::io::copy(&mut std::io::repeat(0).take(2_097_153), &mut out).unwrap();
        let packed = out.finish().unwrap();
        fs::write(&path, &packed).unwrap();
        let pin = format!("{:x}", Sha256::digest(&packed));
        assert!(read::<()>(&path, "")
            .unwrap_err()
            .contains("catalog hash mismatch"));
        assert_eq!(
            read::<()>(&path, &pin).unwrap_err(),
            "archive exceeds 2097152 bytes"
        );
        fs::remove_file(path).unwrap();
    }

    fn profile_bindings() {
        use retail_formulas::fury::profile::Control;
        for (i, (kind, source, expected, level)) in [
            (
                Control::Elkardia,
                include_str!("../../fury-poc/hero.simc"),
                Wearer::BloodElf81,
                81,
            ),
            (
                Control::Mid1,
                include_str!("../../fury-poc/inputs/MID1.simc"),
                Wearer::Pandaren90,
                90,
            ),
            (
                Control::Mid2,
                include_str!("../../fury-poc/inputs/MID2.simc"),
                Wearer::Dwarf90,
                90,
            ),
        ]
        .into_iter()
        .enumerate()
        {
            let actor = kind.load_static(source).unwrap();
            let wearer = Wearer::from_profile(&actor).unwrap();
            assert_eq!(wearer, expected);
            assert_eq!(Wearer::ALL[i], expected);
            assert_eq!(wearer.index(), i);
            assert_eq!(wearer.level(), level);
        }
    }

    #[test]
    fn allied_race_masks_match_flags_in_both_pinned_builds() {
        let pins: BTreeMap<String, [String; 3]> =
            serde_json::from_str(include_str!("../captures.json")).unwrap();
        let mut counts = [0; 3];
        for (snapshot, [_, _, hash]) in pins {
            let catalog = Catalog::load(Path::new(ROOT), &snapshot).unwrap();
            let req: Records<[String; 14]> =
                read(&catalog.path.join("requirements.json.gz"), &hash).unwrap();
            for (id, pair) in BTreeMap::from_iter(req.items) {
                let [Some(a), Some(b)] = pair else { continue };
                if a != b || matches!((a[1].as_str(), a[2].as_str()), ("0", "0") | ("-1", "-1")) {
                    continue;
                }
                let side = a[9].parse::<u32>().unwrap() & 3;
                let low = a[1].parse::<i64>().unwrap();
                // Flags_1 gives an independent faction label for every restricted
                // item in these captures, including items a Warrior cannot wear.
                assert!(matches!(side, 1 | 2));
                assert_eq!(low & (1 << 11) != 0, side == 2);
                assert_eq!(low & (1 << 13) != 0, side == 1);
                let rules = &catalog.decisions[&id];
                let wrong_slot = rules.decision(Wearer::Dwarf90) == Err("wrong_slot");
                for (wearer, faction) in [
                    (Wearer::DarkIronDwarf81, 2),
                    (Wearer::DarkIronDwarf90, 2),
                    (Wearer::MagharOrc81, 1),
                    (Wearer::MagharOrc90, 1),
                ] {
                    let expected = if wrong_slot {
                        Some("wrong_slot")
                    } else if side == faction {
                        None
                    } else {
                        Some("race")
                    };
                    assert_eq!(
                        rules.decision(wearer).err(),
                        expected,
                        "{snapshot} {id} {wearer:?}"
                    );
                }
                counts[if wrong_slot { 0 } else { side as usize }] += 1;
                println!(
                    "faction_mask,{snapshot},{id},{},{},{side},{wrong_slot}",
                    a[1], a[2]
                );
            }
        }
        assert_eq!(counts, [100, 31, 12]);
    }

    #[test]
    fn one_bit_masks_distinguish_compact_ids_from_client_ids() {
        for bit in 0..128 {
            let mask = 1u128 << bit;
            let mut f = fields(1);
            f[1] = (mask as i64).to_string();
            f[2] = ((mask >> 64) as i64).to_string();
            let rules = super::classify([4, 4, 1], &f).unwrap();
            for level in [81, 90] {
                for (name, expected) in [("dark_iron_dwarf", 11), ("maghar_orc", 13)] {
                    let w = Wearer::for_identity(name, level).unwrap();
                    assert_eq!(
                        rules.decision(w).is_ok(),
                        bit == expected,
                        "{w:?} bit {bit}"
                    );
                }
            }
        }
    }

    #[test]
    fn binding_and_price_boundary() {
        profile_bindings();
        check_catalog_limits();
        let root = Path::new(ROOT);
        assert!(Catalog::load(root, "../eu-20261224").is_err());
        let mut db = Catalog::load(root, "us-20261225").unwrap();
        let path = db.path.join("classes.json.gz");
        assert!(read::<Records<[u32; 3]>>(&path, "").is_err());
        let (_, (lot, price)) = db
            .collect(1151, u64::MAX, (0, 0), |s, a, r| {
                if r.is_ok() {
                    *s = (a.id, a.buyout.unwrap());
                }
            })
            .unwrap();
        assert_ne!(lot, 0);
        for budget in [price - 1, price] {
            let (_, accepted) = db
                .collect(1151, budget, None, |s, a, r| {
                    if a.id == lot {
                        *s = Some(r.is_ok());
                    }
                })
                .unwrap();
            assert_eq!(accepted, Some(budget == price));
        }
        // Inject an item with three distinct reasons to ensure that the
        // single-wearer adapter selects the corresponding joint decision.
        let (_, id) = db
            .collect(1151, price, 0, |id, a, _| {
                if a.id == lot {
                    *id = a.item.id;
                }
            })
            .unwrap();
        assert_ne!(id, 0);
        let mut decisions = [Err("other"); RACES.len()];
        decisions[..3].copy_from_slice(&[Err("blood_elf"), Err("pandaren"), Err("dwarf")]);
        db.decisions
            .insert(id, Rules::Different(Box::new(decisions)));
        for (i, wearer) in Wearer::ALL.into_iter().enumerate() {
            let (_, actual) = db
                .collect_for(wearer, 1151, price, None, |value, a, r| {
                    if a.id == lot {
                        *value = Some(r);
                    }
                })
                .unwrap();
            assert_eq!(actual, Some(decisions[i]));
        }
        db.sources.reverse();
        assert!(db.collect(1151, 0, (), |_, _, _| {}).is_err());
    }

    #[test]
    fn account_for_every_realm_before_modifier_and_level_checks() {
        let mut total = 0;
        let mut admitted = [0; 8];
        for (name, realms) in [
            ("eu-20261224", &[1925, 1403][..]),
            ("eu-20261225-0022", &[1925, 1403]),
            ("eu-20261225-0622", &[1925, 1403]),
            ("us-20261225", &[127, 3693, 1151]),
            ("us-20261225-0018", &[127, 3693, 1151, 11, 3676]),
        ] {
            let catalog = Catalog::load(Path::new(ROOT), name).unwrap();
            for &realm in realms {
                let (receipt, counts) = catalog
                    .collect_all(realm, 12_500_000, BTreeMap::new(), |counts, a, rules| {
                        let mask = rules
                            .iter()
                            .enumerate()
                            .fold(0, |m, (i, r)| m | (usize::from(r.is_ok()) << i));
                        admitted[mask] += 1;
                        let r = rules[0];
                        if let Ok(rule) = r {
                            assert!(
                                rule.slots != 0
                                    && !a.item.is_pet()
                                    && a.buyout.unwrap() <= 12_500_000
                            );
                        }
                        *counts
                            .entry(r.err().unwrap_or("eligible"))
                            .or_insert(0usize) += 1;
                    })
                    .unwrap();
                assert_eq!(receipt.rows, counts.values().sum::<usize>());
                total += receipt.rows;
                println!(
                    "{name} {realm} {} {}",
                    receipt.rows,
                    serde_json::to_string(&counts).unwrap()
                );
            }
        }
        assert_eq!(total, 428_022);
        println!("wearer masks {admitted:?}");
        assert_eq!(admitted.iter().sum::<usize>(), total);
        // Pinned input, before variant-specific checks. Only the elf and
        // dwarf have any qualifying offers outside the common pool.
        assert_eq!(admitted, [393_668, 205, 0, 0, 79, 0, 0, 34_070]);
    }
}

#[cfg(test)]
mod owned_price {
    use super::*;
    const MAX_COPPER: u64 = 12_500_000;

    #[test]
    fn only_a_purchase_requires_a_buyout_and_an_affordable_price() {
        let catalog = Catalog::load(
            Path::new("../../apps/web/tests/auction/completion/fixtures"),
            "us-20261225",
        )
        .unwrap();
        // Physical copy of lot 1859362742 from realm 1151. Vary only the terms.
        let mut a: Auction = serde_json::from_str(r#"{"id":1859362742,"item":{"id":159161,"bonus_lists":[6654,1712],"modifiers":[{"type":9,"value":81},{"type":28,"value":3595}]},"buyout":7019900,"quantity":1,"time_left":"VERY_LONG"}"#).unwrap();
        let physical = catalog.rules(&a, Some(MAX_COPPER)).all();
        assert!(physical.iter().all(|d| d.is_ok_and(|v| v.slots == 1)));
        for price in [
            None,
            Some(1),
            Some(MAX_COPPER),
            Some(MAX_COPPER + 1),
            Some(u64::MAX),
        ] {
            a.buyout = price;
            a.bid = Some(1);
            assert_eq!(catalog.rules(&a, None).all(), physical);
            for cap in [0, 1, MAX_COPPER, u64::MAX] {
                let trade = match price {
                    None => [Err("bid_only"); 3],
                    Some(p) if p > cap => [Err("over_budget"); 3],
                    _ => physical,
                };
                assert_eq!(catalog.rules(&a, Some(cap)).all(), trade);
            }
        }
        a.item.pet_species_id = Some(1);
        assert_eq!(catalog.rules(&a, None).all(), [Err("pet"); 3]);
        a.item.pet_species_id = None;
        a.item.id = i32::MAX;
        assert_eq!(catalog.rules(&a, None).all(), [Err("catalog_missing"); 3]);
    }
}

#[cfg(test)]
mod identities {
    use super::*;
    use std::collections::BTreeSet;

    #[test]
    fn each_identity_is_unique_and_round_trips() {
        assert_eq!(RACES.len(), retail_formulas::fury::profile::RACES.len());
        for (name, id, _) in RACES {
            assert_eq!(retail_formulas::fury::profile::race_id(name), Some(id));
        }
        let mut pairs = BTreeSet::new();
        for (i, w) in Wearer::SUPPORTED.into_iter().enumerate() {
            assert_eq!(i, w.index());
            assert!(pairs.insert((w.race(), w.level())));
            assert_eq!(Wearer::for_identity(w.race(), w.level()).unwrap(), w);
        }
        for name in [
            "human",
            "tauren",
            "goblin",
            "highmountain_tauren",
            "draenei",
            "dracthyr_horde",
            "dracthyr_alliance",
            "pandaren_alliance",
            "pandaren_horde",
            "kul_tiran",
            "night_elf",
            "gnome",
            "orc",
            "troll",
            "dark_iron_dwarf",
            "maghar_orc",
            "worgen",
            "dwarf",
            "pandaren",
            "blood_elf",
        ] {
            for level in [81, 90] {
                assert!(pairs.contains(&(name, level)));
            }
            for level in [0, 80, 82, 89, 91, 255] {
                assert!(Wearer::for_identity(name, level).is_err());
            }
        }
        for (lvl, w) in [(81, Wearer::NightElf81), (90, Wearer::NightElf90)] {
            for mode in ["night_elf_day", "night_elf_night"] {
                assert_eq!(Wearer::for_identity(mode, lvl), Ok(w));
            }
        }
        for bad in [
            "night_elf_dawn",
            "",
            "Human",
            "orc ",
            "Troll",
            "gnome ",
            "human ",
        ] {
            assert!(Wearer::for_identity(bad, 81).is_err());
        }
    }

    #[test]
    fn both_levels_use_every_required_bit_and_the_right_faction() {
        let mut state = 0x5bad2265_u32;
        let mut draw = || {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            state
        };
        for i in 0..4096 {
            let class = if i % 7 == 3 { 2 } else { 1 };
            let race = match i % 11 {
                0 => 0,
                1 => u32::MAX,
                2 => 1 << 27,
                3 => 1 << 21,
                4 => 7 << 23,
                5 => 1 << 11,
                6 => 1 << 13,
                _ => draw(),
            };
            let high = if i % 3 == 0 { 0 } else { u32::MAX };
            let skill = i % 17 == 0;
            let flags = draw() >> 10;
            let mut fields = std::array::from_fn(|_| "0".to_owned());
            fields[0] = class.to_string();
            fields[1] = (race as i32).to_string();
            fields[2] = (high as i32).to_string();
            fields[3] = u8::from(skill).to_string();
            fields[9] = flags.to_string();
            fields[13] = "1".into();
            let rules = classify([4, 4, 1], &fields).unwrap();
            for w in Wearer::SUPPORTED {
                let (bits, denied) = match w.race() {
                    "human" => (1, 1),
                    "dwarf" => (4, 1),
                    "tauren" => (32, 2),
                    "goblin" => (256, 2),
                    "blood_elf" => (512, 2),
                    "worgen" => (1 << 21, 1),
                    "pandaren" => (7 << 23, 3),
                    "highmountain_tauren" => (1 << 27, 2),
                    "draenei" => (1 << 10, 1),
                    "dracthyr_horde" => (1 << 15, 2),
                    "dracthyr_alliance" => (1 << 16, 1),
                    "pandaren_alliance" => (1 << 24, 1),
                    "pandaren_horde" => (1 << 25, 2),
                    "kul_tiran" => (1 << 31, 1),
                    "night_elf" => (1 << 3, 1),
                    "gnome" => (1 << 6, 1),
                    "orc" => (1 << 1, 2),
                    "troll" => (1 << 7, 2),
                    "dark_iron_dwarf" => (1 << 11, 1),
                    "maghar_orc" => (1 << 13, 2),
                    name => panic!("{name}"),
                };
                let expected = if class == 2 {
                    Some("class")
                } else if (race != 0 || high != 0) && race & bits != bits {
                    Some("race")
                } else if skill {
                    Some("unverified_requirement")
                } else if flags & denied != 0 {
                    Some("faction")
                } else {
                    None
                };
                assert_eq!(rules.decision(w).err(), expected, "case {i} {w:?}");
            }
        }
    }
}
