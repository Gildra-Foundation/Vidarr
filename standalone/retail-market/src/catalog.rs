//! Trusted auction catalogs for the level-81 Blood Elf Fury control.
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
type Decision = std::result::Result<Eligible, &'static str>;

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

fn classify(kind: [u32; 3], fields: &[String; 14]) -> Decision {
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
    // Blood Elf, Horde, no profession evidence. Required player level is
    // resolved from the actual bonus list later, never from a base item.
    let args = [
        fields[0].len() as f64,
        fields[1].len() as f64,
        1.,
        10.,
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
        1.,
        0.,
        81.,
    ];
    if retail_equip::restrictions(&data, &args, &mut out).map_err(|_| "invalid_requirement")? != 0 {
        return Err(match out[0] as u8 {
            1 => "class",
            2 => "race",
            5 => "faction",
            _ => "unverified_requirement",
        });
    }
    Ok(Eligible {
        kind,
        slots,
        limited: field(10)? != 0.,
        set: field(11)? != 0.,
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
    decisions: HashMap<i32, Decision>,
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
                (id, rule)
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
        mut state: T,
        mut visit: impl FnMut(&mut T, Auction, Decision),
    ) -> Result<(Receipt, T), String> {
        let info = snapshot::read(&self.path, realm, &self.manifest, |a| {
            let rule = match a.buyout {
                _ if a.item.is_pet() => Err("pet"),
                None => Err("bid_only"),
                Some(price) if price > budget => Err("over_budget"),
                Some(_) => self
                    .decisions
                    .get(&a.item.id)
                    .copied()
                    .unwrap_or(Err("catalog_missing")),
            };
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
            assert_eq!(classify([4, 4, 1], &f).err(), reason);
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

    #[test]
    fn binding_and_price_boundary() {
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
        db.sources.reverse();
        assert!(db.collect(1151, 0, (), |_, _, _| {}).is_err());
    }

    #[test]
    fn account_for_every_realm_before_modifier_and_level_checks() {
        let mut total = 0;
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
                    .collect(realm, 12_500_000, BTreeMap::new(), |counts, a, r| {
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
    }
}
