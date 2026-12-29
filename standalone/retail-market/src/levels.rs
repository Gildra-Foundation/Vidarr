//! Independent check of a resolved item level. A lookup can only veto an item.
//! The table contains one sorted key per physical variant, not per purchase.
use crate::snapshot::Item;
use serde::Deserialize;
use std::{fs::File, path::Path};

const SHA256: &str = "439f2d4ea90be88e4a512c8e381ee124c3cc180dba57e2d247c9bf92e559f687";
const BYTES: usize = 1_604_234;

#[derive(Deserialize)]
struct Entry(i32, i32, Vec<i32>, Vec<[i32; 2]>, Option<i32>);

impl Entry {
    fn key(&self) -> (i32, i32, &[i32], &[[i32; 2]]) {
        (self.0, self.1, &self.2, &self.3)
    }
}

pub struct Levels(Vec<Entry>);

pub fn load(dir: &Path) -> Result<Levels, String> {
    let file = File::open(dir.join("levels.json.gz")).map_err(|e| e.to_string())?;
    let raw = crate::dbc::verified(file, BYTES, SHA256)?;
    decode(&raw)
}

fn decode(raw: &str) -> Result<Levels, String> {
    use sha2::{Digest, Sha256};
    let (source, entries): (String, Vec<Entry>) =
        serde_json::from_str(raw).map_err(|e| e.to_string())?;
    let pins = Sha256::digest(include_bytes!("../captures.json"));
    if source != format!("{pins:x}")
        || entries.is_empty()
        || entries.windows(2).any(|p| p[0].key() >= p[1].key())
    {
        return Err("unverified level sources or variant order".into());
    }
    Ok(Levels(entries))
}

impl Levels {
    /// Compatibility entry point for the original level-81 control.
    pub fn check(&self, item: &Item, level: i32) -> Result<(), &'static str> {
        self.check_for(item, level, 81)
    }

    /// The pinned capture keys have neither player curves nor player-level
    /// bonuses. The same independent drop-level check applies to both tested
    /// levels. Validate the required character level separately in intake.
    pub fn check_for(&self, item: &Item, level: i32, player_level: u8) -> Result<(), &'static str> {
        if !matches!(player_level, 81 | 90) {
            return Err("unsupported_player_level");
        }
        if item.is_pet() {
            return Err("level_unknown");
        }
        let index = self
            .0
            .binary_search_by(|row| {
                let (id, context, bonuses, mods) = row.key();
                (id, context, bonuses)
                    .cmp(&(item.id, item.context, item.bonus_lists.as_slice()))
                    .then_with(|| {
                        mods.iter()
                            .copied()
                            .cmp(item.modifiers.iter().map(|m| [m.kind, m.value]))
                    })
            })
            .map_err(|_| "level_unknown")?;
        match self.0[index].4 {
            Some(expected) if expected == level && level > 0 => Ok(()),
            _ => Err("level_disagreement"),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::snapshot::Modifier;

    fn table() -> Levels {
        load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("data")).unwrap()
    }

    fn variant(Entry(id, context, bonuses, mods, _): &Entry) -> Item {
        Item {
            id: *id,
            context: *context,
            bonus_lists: bonuses.clone(),
            modifiers: mods
                .iter()
                .map(|&[kind, value]| Modifier { kind, value })
                .collect(),
            ..Item::default()
        }
    }

    #[test]
    fn all_dbc_levels_before_slot_restrictions() {
        use crate::dbc;
        use std::collections::BTreeMap;
        let db = dbc::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("data")).unwrap();
        let levels = table();
        let mut outcomes = BTreeMap::new();
        let mut eligible = [0; 2];
        let mut compared = 0;
        let mut examples = Vec::new();
        for row in &levels.0 {
            let item = variant(row);
            let result = match dbc::inputs(&item) {
                Err(why) => why.to_owned(),
                Ok((mut input, stats)) => {
                    // Same craft flag as AllocationTables::resolve_with.
                    input.crafted_or_redirected = stats.crafted != [0, 0] || stats.redirect != 0;
                    input.player_level = 81;
                    let first = db.levels.scale(input);
                    input.player_level = 90;
                    let second = db.levels.scale(input);
                    compared += 1;
                    assert_eq!(first, second, "{item:?}");
                    match first {
                        Err(why) => format!("{why:?}"),
                        Ok(scaling) => {
                            let value = i32::from(scaling.level);
                            let agree = row.4 == Some(value);
                            for (i, player_level) in [81, 90].into_iter().enumerate() {
                                assert_eq!(
                                    levels.check_for(&item, value, player_level).is_ok(),
                                    agree
                                );
                                eligible[i] +=
                                    usize::from(agree && scaling.required <= player_level);
                            }
                            if !agree && examples.len() < 5 {
                                examples.push((row.0, value, row.4));
                            }
                            if agree {
                                "matched"
                            } else if row.4.is_none() {
                                "build_conflict"
                            } else {
                                "mismatch"
                            }
                            .to_owned()
                        }
                    }
                }
            };
            *outcomes.entry(result).or_insert(0usize) += 1;
        }
        println!("DBC {outcomes:?} first conflicts (id, DBC, LibBonusId) {examples:?}");
        println!("DBC 81/90 comparisons {compared}, agreed within level requirement {eligible:?}");
        assert_eq!(compared, 31_781);
        assert_eq!(eligible, [16_458, 19_921]);
        assert_eq!(outcomes.values().sum::<usize>(), compared);
        assert_eq!(outcomes["matched"], 19_921);
        assert_eq!(outcomes["mismatch"], 11_677);
        assert_eq!(outcomes["build_conflict"], 4);
    }

    #[test]
    fn exact_lookup_and_adjacent_rejection_for_all_pinned_variants() {
        let levels = table();
        let mut disputed = Vec::new();
        for row @ Entry(id, _, _, _, expected) in &levels.0 {
            let item = variant(row);
            if let Some(level) = *expected {
                assert_eq!(levels.check(&item, level), Ok(()));
                for player in [81, 90] {
                    assert_eq!(levels.check_for(&item, level, player), Ok(()));
                    for other in [level - 1, level + 1] {
                        assert_eq!(
                            levels.check_for(&item, other, player),
                            Err("level_disagreement")
                        );
                    }
                }
            } else {
                disputed.push(*id);
                for other in [0, 24, 48, 90, 220] {
                    for player in [81, 90] {
                        assert_eq!(
                            levels.check_for(&item, other, player),
                            Err("level_disagreement")
                        );
                    }
                }
            }
        }
        assert_eq!(levels.0.len(), 31_781);
        assert_eq!(disputed, [245750, 245829, 245846, 245855]);
    }

    #[test]
    fn no_variant_fallback_or_reordering() {
        let levels = table();
        let mut item = Item {
            id: 816,
            bonus_lists: vec![13618, 13615, 13617],
            modifiers: vec![
                Modifier { kind: 9, value: 14 },
                Modifier { kind: 28, value: 6 },
            ],
            ..Item::default()
        };
        assert_eq!(levels.check(&item, 17), Ok(()));
        for player in u8::MIN..=u8::MAX {
            let expected = if player == 81 || player == 90 {
                Ok(())
            } else {
                Err("unsupported_player_level")
            };
            assert_eq!(levels.check_for(&item, 17, player), expected);
        }
        let unknown = |item: &Item| {
            for player in [81, 90] {
                assert_eq!(levels.check_for(item, 17, player), Err("level_unknown"));
            }
        };
        item.context = 9999;
        unknown(&item);
        item.context = 0;
        item.bonus_lists.reverse();
        unknown(&item);
        item.bonus_lists.reverse();
        item.modifiers.reverse();
        unknown(&item);
        item.modifiers.reverse();
        item.pet_species_id = Some(123);
        unknown(&item);
    }

    #[test]
    fn duplicate_or_unpinned_sources_are_rejected() {
        use sha2::{Digest, Sha256};
        let pin = format!("{:x}", Sha256::digest(include_bytes!("../captures.json")));
        let row = "[1,0,[],[],1]";
        assert!(decode(&format!(r#"["other",[{row}]]"#)).is_err());
        assert!(decode(&format!(r#"["{pin}",[{row},{row}]]"#)).is_err());
        assert!(decode(&format!(r#"["{pin}",[{row}]]"#)).is_ok());
    }
}
