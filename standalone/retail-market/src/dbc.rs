//! Immutable item data for the retail market. Loading is independent of
//! the character, auction snapshot and any combat calculation.
use crate::snapshot::Item;
use flate2::read::MultiGzDecoder;
use retail_formulas::{
    market_allocations::{AllocationTables, StatModifiers},
    market_gear::{Equipment, GearTables},
    market_level::{BareBudget, LevelError, LevelInput, LevelTables},
    market_stats::BareItem,
    market_weapon::WeaponTables,
};
use sha2::{Digest, Sha256};
use std::{fs::File, io::Read, path::Path};

pub struct Tables {
    pub levels: LevelTables,
    pub weapons: WeaponTables,
    pub stats: AllocationTables,
    pub gear: GearTables,
}

pub(crate) fn verified(input: impl Read, bytes: usize, digest: &str) -> Result<String, String> {
    // Read one byte past the pinned size to detect expansion and force gzip
    // trailer validation even when the expected text prefix is complete.
    let mut text = String::with_capacity(bytes + 1);
    MultiGzDecoder::new(input)
        .take(bytes as u64 + 1)
        .read_to_string(&mut text)
        .map_err(|e| e.to_string())?;
    if text.len() != bytes || format!("{:x}", Sha256::digest(text.as_bytes())) != digest {
        return Err("unverified DBC content".into());
    }
    Ok(text)
}

fn table<T>(
    dir: &Path,
    name: &str,
    bytes: usize,
    digest: &str,
    parse: fn(&str) -> Option<T>,
) -> Result<T, String> {
    let file = File::open(dir.join(name)).map_err(|e| format!("{name}: {e}"))?;
    let text = verified(file, bytes, digest).map_err(|e| format!("{name}: {e}"))?;
    parse(&text).ok_or_else(|| format!("{name}: invalid DBC layout"))
}

/// One verified build (12.1.0.69587 with the two market tuning rows).
/// Each decompressed source buffer is dropped before loading the next.
pub fn load(dir: &Path) -> Result<Tables, String> {
    Ok(Tables {
        levels: table(
            dir,
            "levels3.db.gz",
            3_660_441,
            "628fdaf71f827f141767a1c7dea220cce225b0cbbff975891a138caa4adb99e0",
            LevelTables::parse,
        )?,
        weapons: table(
            dir,
            "weapons.db.gz",
            989_239,
            "76ded7e3317e622bbebe61ac43982f7e26e0848623db577c6c7eac74c9e95b23",
            WeaponTables::parse,
        )?,
        stats: table(
            dir,
            "stats.db.gz",
            3_718_527,
            "4bf6827cbe773ac07d488d09b7e5fa86c29c91a87c8bb9f777e030a7d607d096",
            AllocationTables::parse,
        )?,
        gear: table(
            dir,
            "gear.db.gz",
            3_022_521,
            "37245b4155a4f6f94833f688d5cae76dae2c845fc002b4a8e924da4f279bb80b",
            GearTables::parse,
        )?,
    })
}

pub(crate) fn inputs(item: &Item) -> Result<(LevelInput<'_>, StatModifiers), &'static str> {
    inputs_for(item, 81)
}

pub(crate) fn inputs_for(
    item: &Item,
    player_level: u8,
) -> Result<(LevelInput<'_>, StatModifiers), &'static str> {
    if !(1..=90).contains(&player_level) {
        return Err("unsupported_player_level");
    }
    let mut level = LevelInput {
        item: item.id,
        player_level: i32::from(player_level),
        drop_level: 0,
        tuning: 0,
        crafted_or_redirected: false,
        bonuses: &item.bonus_lists,
    };
    let mut stats = StatModifiers::default();
    let mut seen = 0u128;
    for m in &item.modifiers {
        let value = m.value;
        if !(0..=10_000_000).contains(&value) {
            return Err("invalid_modifier");
        }
        match m.kind {
            9 if (1..=90).contains(&value) => level.drop_level = value,
            28 if value > 0 => level.tuning = value,
            29 | 30 if matches!(value, 32 | 36 | 40 | 49) => {
                stats.crafted[(m.kind - 29) as usize] = value;
            }
            64 if value > 0 => stats.redirect = value,
            // Crafting provenance stays in the physical key. Its values do
            // not replace the two stat selectors or the ordered bonus list.
            38..=51 => (),
            9 | 28..=30 | 64 => return Err("invalid_modifier"),
            _ => return Err("unknown_modifier"),
        }
        let bit = 1u128 << m.kind;
        if seen & bit != 0 {
            return Err("duplicate_modifier");
        }
        seen |= bit;
    }
    Ok((level, stats))
}

pub fn validate_modifiers(item: &Item) -> Result<(), &'static str> {
    inputs(item).map(|_| ())
}

impl Tables {
    /// Resolution supplies the raw item, including all constraints, sockets
    /// and effect descriptors. It never grants eligibility or evaluates procs.
    pub fn resolve(&self, item: &Item) -> Result<(BareBudget, BareItem, Equipment), &'static str> {
        self.resolve_for(item, 81)
    }

    /// Character level affects scaling curves, independently of the level
    /// on the auction and the level required to equip the resolved item.
    pub fn resolve_for(
        &self,
        item: &Item,
        player_level: u8,
    ) -> Result<(BareBudget, BareItem, Equipment), &'static str> {
        if item.id <= 0
            || item.is_pet()
            || !(0..=10_000).contains(&item.context)
            || item.bonus_lists.len() > 20
            || item
                .bonus_lists
                .iter()
                .any(|id| !(1..=1_000_000).contains(id))
        {
            return Err("invalid_item");
        }
        let (level, stats) = inputs_for(item, player_level)?;
        self.gear
            .resolve(&self.levels, &self.weapons, &self.stats, level, stats)
            .map_err(|why| match why {
                LevelError::UnknownItem => "unknown_item",
                LevelError::UnknownBonus => "unknown_bonus",
                LevelError::UnknownTuning => "unknown_tuning",
                LevelError::UnknownCurve => "unknown_curve",
                LevelError::MissingConfig => "missing_config",
                LevelError::OutOfRange(_) => "out_of_range",
                LevelError::Unsupported => "unsupported",
            })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::snapshot::Modifier;
    use flate2::{write::GzEncoder, Compression};
    use retail_formulas::hybrid::NativeConversion;
    use std::{io::Write, sync::OnceLock};

    fn tables() -> &'static Tables {
        static DB: OnceLock<Tables> = OnceLock::new();
        DB.get_or_init(|| load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("data")).unwrap())
    }

    fn item(id: i32, bonuses: &[i32], modifiers: &[(i32, i32)]) -> Item {
        Item {
            id,
            bonus_lists: bonuses.to_vec(),
            modifiers: modifiers
                .iter()
                .map(|&(kind, value)| Modifier { kind, value })
                .collect(),
            ..Item::default()
        }
    }

    #[test]
    fn verifies_exact_length_digest_and_gzip_trailer() {
        let mut gz = GzEncoder::new(Vec::new(), Compression::fast());
        gz.write_all(b"abc").unwrap();
        let data = gz.finish().unwrap();
        let digest = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
        assert_eq!(verified(&data[..], 3, digest).unwrap(), "abc");
        assert!(verified(&data[..], 3, "invalid").is_err());
        assert!(verified(&data[..], 4, digest).is_err());
        assert!(verified(&data[..data.len() - 1], 3, digest).is_err());
        assert!(verified(&[&data[..], &data[..]].concat()[..], 3, digest).is_err());
    }

    #[test]
    fn modifier_domain_and_uniqueness() {
        for kind in -1..=128 {
            let value = if matches!(kind, 29 | 30) { 32 } else { 1 };
            let m = (kind, value);
            let valid = matches!(kind, 9 | 28..=30 | 38..=51 | 64);
            let result = validate_modifiers(&item(1, &[], &[m]));
            if valid {
                assert_eq!(result, Ok(()));
                assert_eq!(
                    validate_modifiers(&item(1, &[], &[m, m])),
                    Err("duplicate_modifier")
                );
            } else {
                assert_eq!(result, Err("unknown_modifier"));
            }
        }
        for invalid in [
            (9, 0),
            (9, 91),
            (28, 0),
            (29, 0),
            (30, 7),
            (38, -1),
            (64, 0),
            (51, 10_000_001),
        ] {
            assert_eq!(
                validate_modifiers(&item(1, &[], &[invalid])),
                Err("invalid_modifier")
            );
        }
        for stat in [32, 36, 40, 49] {
            let variant = item(
                123,
                &[11, 5, 11],
                &[
                    (30, stat),
                    (29, 40),
                    (64, 21),
                    (9, 90),
                    (28, 6772),
                    (51, 10_000_000),
                ],
            );
            let (level, stats) = inputs(&variant).unwrap();
            assert_eq!(level.bonuses, [11, 5, 11]);
            assert_eq!(
                (
                    level.item,
                    level.player_level,
                    level.drop_level,
                    level.tuning
                ),
                (123, 81, 90, 6772)
            );
            assert_eq!((stats.crafted, stats.redirect), ([40, stat], 21));
        }
    }

    #[test]
    fn scaling_is_bound_to_the_actor_and_never_replaces_drop_or_required_level() {
        let real = item(121004, &[6654, 1719], &[(9, 70), (28, 2949)]);
        for actor in 1..=90 {
            let (level, _) = inputs_for(&real, actor).unwrap();
            assert_eq!(level.player_level, i32::from(actor));
            assert_eq!((level.drop_level, level.tuning), (70, 2949));
        }
        let db = tables();
        let base = db.resolve(&real).unwrap().0.scaling;
        assert_eq!(base, db.resolve_for(&real, 81).unwrap().0.scaling);
        assert_eq!(base, db.resolve_for(&real, 90).unwrap().0.scaling);
        assert_eq!(base.required, 40);
        for actor in [0, 91, 255] {
            assert_eq!(
                db.resolve_for(&real, actor).unwrap_err(),
                "unsupported_player_level"
            );
        }

        // Exercise the player-level path even when every archived lot
        // is on a flat part of its curve. Only the level table is synthetic.
        let mut fixture = load(Path::new("data")).unwrap();
        fixture.levels = LevelTables::parse(
            "levels-v3 12.1.0.69587
i 121004 44 901 0 40 2 4 4 1
p 92181 44 44
p 901 1 11
p 901 90 100",
        )
        .unwrap();
        let plain = item(121004, &[], &[]);
        for actor in 1..=90 {
            assert_eq!(inputs_for(&plain, actor).unwrap().0.drop_level, 0);
            let (budget, row, _) = fixture.resolve_for(&plain, actor).unwrap();
            let expected = 10 + u16::from(actor);
            assert_eq!(budget.scaling.level, expected);
            assert_eq!(row.armor.level, u32::from(expected));
            assert_eq!(budget.scaling.required, 40);
        }
        assert_eq!(fixture.resolve(&plain).unwrap().0.scaling.level, 91);
    }

    #[test]
    fn unknown_inputs_never_yield_partial_stats() {
        let valid = item(40955, &[], &[]);
        let mut pet = valid.clone();
        pet.pet_species_id = Some(42);
        let mut invalid_context = valid;
        invalid_context.context = 10_001;
        for (request, why) in [
            (pet, "invalid_item"),
            (invalid_context, "invalid_item"),
            (item(0, &[], &[]), "invalid_item"),
            (item(40955, &[0], &[]), "invalid_item"),
            (item(40955, &[1; 21], &[]), "invalid_item"),
            (item(40955, &[], &[(28, 1), (28, 2)]), "duplicate_modifier"),
            (item(40955, &[], &[(52, 1)]), "unknown_modifier"),
            (item(40955, &[], &[(28, 9_999_999)]), "unknown_tuning"),
            (item(40955, &[], &[(64, 9_999_999)]), "unknown_item"),
            (item(40955, &[999_999], &[]), "unknown_bonus"),
            (item(9_999_999, &[], &[]), "unknown_item"),
        ] {
            assert_eq!(tables().resolve(&request).unwrap_err(), why);
        }
    }

    #[test]
    fn plate_crafted_ratings_weapon_and_effect_descriptors() {
        let db = tables();
        let fury = NativeConversion::for_spec(72).unwrap();
        let plate = item(121004, &[6654, 1719], &[(9, 70), (28, 2949)]);
        let (budget, raw, gear) = db.resolve(&plate).unwrap();
        assert_eq!((budget.scaling.level, budget.scaling.required), (62, 40));
        assert_eq!((budget.class, budget.subclass, budget.inventory), (4, 4, 1));
        assert_eq!(gear, Equipment::default());
        let stats = raw.applied(fury).unwrap();
        assert_eq!([stats[0], stats[2], stats[30], stats[36]], [13, 20, 26, 33]);

        let mut crafted = item(
            237918,
            &[12249, 12248, 4785, 12496],
            &[
                (28, 3615),
                (29, 49),
                (30, 36),
                (38, 7),
                (39, 52363),
                (40, 2717),
                (41, 67),
                (42, 219),
            ],
        );
        crafted.context = 13;
        let (budget, raw, _) = db.resolve(&crafted).unwrap();
        assert_eq!((budget.scaling.level, budget.scaling.required), (174, 81));
        let expected = raw.applied(fury).unwrap();
        assert_eq!(
            [
                expected[0],
                expected[2],
                expected[28],
                expected[29],
                expected[36]
            ],
            [42, 534, 37, 37, 132]
        );
        for _ in 0..crafted.modifiers.len() {
            crafted.modifiers.rotate_left(1);
            assert_eq!(
                db.resolve(&crafted).unwrap().1.applied(fury),
                Some(expected)
            );
        }

        let (weapon, _, _) = db.resolve(&item(3853, &[], &[(28, 1418)])).unwrap();
        let damage = weapon.weapon.unwrap();
        assert_eq!((damage.min, damage.max, damage.speed), (6, 10, 3.6));
        assert!((damage.combat_dps - 2.2496399879455566).abs() < 1e-12);
        let (budget, _, gear) = db.resolve(&item(245750, &[], &[])).unwrap();
        assert_eq!(budget.scaling.required, 90);
        assert!(gear.unique_equipped);
        assert_eq!(gear.spells[0].unwrap().id, 1244254);
    }
}
