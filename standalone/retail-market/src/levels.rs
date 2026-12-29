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
    /// Preserve context, repeated bonuses and the full ordered modifier list.
    /// No allocation and no fallback to another variant of the same item.
    pub fn check(&self, item: &Item, level: i32) -> Result<(), &'static str> {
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
        let mut examples = Vec::new();
        for row in &levels.0 {
            let item = variant(row);
            let result = match dbc::inputs(&item) {
                Err(why) => why.to_owned(),
                Ok((mut input, stats)) => {
                    // Same craft flag as AllocationTables::resolve_with.
                    input.crafted_or_redirected = stats.crafted != [0, 0] || stats.redirect != 0;
                    match db.levels.level(input) {
                        Err(why) => format!("{why:?}"),
                        Ok(value) => {
                            let value = i32::from(value);
                            let agree = row.4 == Some(value);
                            assert_eq!(levels.check(&item, value).is_ok(), agree);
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
        assert_eq!(outcomes.values().sum::<usize>(), 31_781);
    }

    #[test]
    fn exact_lookup_and_adjacent_rejection_for_all_pinned_variants() {
        let levels = table();
        let mut disputed = Vec::new();
        for row @ Entry(id, _, _, _, expected) in &levels.0 {
            let item = variant(row);
            if let Some(level) = *expected {
                assert_eq!(levels.check(&item, level), Ok(()));
                for other in [level - 1, level + 1] {
                    assert_eq!(levels.check(&item, other), Err("level_disagreement"));
                }
            } else {
                disputed.push(*id);
                for other in [0, 24, 48, 90, 220] {
                    assert_eq!(levels.check(&item, other), Err("level_disagreement"));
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
        let unknown = |item: &Item| assert_eq!(levels.check(item, 17), Err("level_unknown"));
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
