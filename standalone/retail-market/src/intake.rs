//! Resolve every eligible physical variant once and retain each lot's price.
//! Only plain plate in the two supported slots reaches the shortlist.
use crate::{
    catalog::{Catalog, Eligible},
    dbc::Tables,
    levels::Levels,
    snapshot::{Auction, Item, Receipt},
};
use retail_formulas::{
    fury::plate::Slots, hybrid::NativeConversion, market_gear::Equipment,
    market_weapon::WeaponDamage, selection::pairs::Offer,
};
use serde::Serialize;
use std::collections::{BTreeMap, HashMap};

pub const MAX_COPPER: u64 = 12_500_000;
pub const SLOT_NAMES: [&str; 16] = [
    "head",
    "neck",
    "shoulders",
    "chest",
    "waist",
    "legs",
    "feet",
    "wrists",
    "hands",
    "finger1",
    "finger2",
    "trinket1",
    "trinket2",
    "back",
    "main_hand",
    "off_hand",
];

#[derive(Default, Serialize)]
pub struct Audit {
    /// Exactly one outcome per input auction.
    pub reasons: BTreeMap<&'static str, usize>,
    /// A ring or a weapon can be compatible with more than one slot.
    pub eligible: [usize; 16],
    pub ordinary: [usize; 16],
    pub distinct_inputs: usize,
}

#[derive(Clone, Copy, Debug, Serialize)]
pub struct Plain {
    level: u16,
    stats: [u32; 6],
    /// Minimum, maximum, seconds per swing and unrounded combat DPS.
    weapon: Option<(u32, u32, f64, f64)>,
}

pub struct Intake {
    pub receipt: Receipt,
    pub audit: Audit,
    pub slots: Slots,
}

type Resolution = Result<Plain, &'static str>;

fn plain(
    rule: Eligible,
    level: u16,
    socket: u32,
    gear: Equipment,
    values: [u32; 46],
    damage: Option<WeaponDamage>,
) -> Resolution {
    if rule.limited || rule.set || socket != 0 || gear != Equipment::default() {
        return Err("effect_or_constraint");
    }
    const KEPT: [usize; 6] = [0, 36, 27, 28, 29, 30];
    if values
        .iter()
        .enumerate()
        .any(|(i, &v)| v != 0 && i != 2 && !KEPT.contains(&i))
    {
        return Err("other_stats");
    }
    if (rule.kind[0] == 2) != damage.is_some() {
        return Err("weapon_mismatch");
    }
    Ok(Plain {
        level,
        stats: KEPT.map(|i| values[i]),
        weapon: damage.map(|w| (w.min, w.max, w.speed, w.combat_dps)),
    })
}

fn resolve(
    db: &Tables,
    levels: &Levels,
    item: &Item,
    rule: Eligible,
    conversion: NativeConversion,
) -> Resolution {
    let (b, s, g) = db.resolve(item)?;
    if [b.class, b.subclass, b.inventory] != rule.kind {
        return Err("catalog_mismatch");
    }
    let level = b.scaling.level;
    if !(1..=1000).contains(&level) || b.scaling.required > 81 {
        return Err("required_level");
    }
    levels.check(item, i32::from(level))?;
    let values = s.applied(conversion).ok_or("stat_conversion")?;
    plain(rule, level, s.socket, g, values, b.weapon)
}

fn count_slots(mask: u16, counts: &mut [usize; 16]) {
    for (i, n) in counts.iter_mut().enumerate() {
        *n += usize::from(mask & (1 << i) != 0);
    }
}

#[derive(Default)]
struct State {
    audit: Audit,
    slots: Slots,
    variants: HashMap<Item, Resolution>,
}
impl State {
    fn record(&mut self, a: &Auction, rule: Eligible, item: Plain) -> &'static str {
        count_slots(rule.slots, &mut self.audit.ordinary);
        let slot = match (rule.kind, rule.slots) {
            ([4, 4, 1], 1) => 0,
            ([4, 4, 5 | 20], 8) => 1,
            _ => return "ordinary_outside_pair",
        };
        // One non-commodity item, purchased once. Never divide buyout by a
        // stack or merge the stock of similar items listed at other prices.
        if a.quantity != 1 {
            return "unverified_quantity";
        }
        self.slots[slot].push(Offer {
            lot: a.id,
            price: a.buyout.expect("buyout checked by Catalog"),
            stats: item.stats,
        });
        ["head", "chest"][slot]
    }
}

/// A complete accounting of the capture, with a deliberately restricted
/// prediction domain. Do not treat this as a full-market ranking.
pub fn collect(
    catalog: &Catalog,
    realm: u32,
    budget: u64,
    db: &Tables,
    levels: &Levels,
    mut trace: impl FnMut(&Auction, u16, &'static str, Option<Plain>),
) -> Result<Intake, String> {
    if budget > MAX_COPPER {
        return Err("price exceeds variant coverage".into());
    }
    let conversion = NativeConversion::for_spec(72).ok_or("unknown spec")?;
    let (receipt, state) = catalog.collect(realm, budget, State::default(), |state, a, rule| {
        let mask = rule.map_or(0, |r| r.slots);
        let mut allocation = None;
        let status = match rule {
            Err(why) => why,
            Ok(rule) => {
                count_slots(mask, &mut state.audit.eligible);
                let result = if let Some(&known) = state.variants.get(&a.item) {
                    known
                } else {
                    let result = resolve(db, levels, &a.item, rule, conversion);
                    state.variants.insert(a.item.clone(), result);
                    result
                };
                match result {
                    Err(why) => why,
                    Ok(item) => {
                        allocation = Some(item);
                        state.record(&a, rule, item)
                    }
                }
            }
        };
        *state.audit.reasons.entry(status).or_default() += 1;
        trace(&a, mask, status, allocation);
    })?;
    let State {
        mut audit,
        slots,
        variants,
    } = state;
    audit.distinct_inputs = variants.len();
    if audit.reasons.values().sum::<usize>() != receipt.rows {
        return Err("incomplete accounting".into());
    }
    Ok(Intake {
        receipt,
        audit,
        slots,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{dbc, levels, snapshot::TimeLeft};
    use std::path::Path;

    const HEAD: Eligible = Eligible {
        kind: [4, 4, 1],
        slots: 1,
        limited: false,
        set: false,
    };
    #[test]
    fn every_stat_channel_is_preserved_or_explicitly_checked() {
        for i in 0..46 {
            let mut values = [0; 46];
            values[i] = 100 + i as u32;
            let resolved = plain(HEAD, 99, 0, Equipment::default(), values, None);
            if let Some(column) = [0, 36, 27, 28, 29, 30].iter().position(|&n| n == i) {
                let mut expected = [0; 6];
                expected[column] = values[i];
                assert_eq!(resolved.unwrap().stats, expected);
            } else if i == 2 {
                assert_eq!(resolved.unwrap().stats, [0; 6]);
            } else {
                assert_eq!(resolved.unwrap_err(), "other_stats");
            }
        }
        let base = Equipment::default();
        for (r, s, g) in [
            (
                Eligible {
                    limited: true,
                    ..HEAD
                },
                0,
                base,
            ),
            (Eligible { set: true, ..HEAD }, 0, base),
            (HEAD, 1, base),
            (
                HEAD,
                0,
                Equipment {
                    unique_equipped: true,
                    ..base
                },
            ),
            (
                HEAD,
                0,
                Equipment {
                    sockets: [0, 0, 4],
                    ..base
                },
            ),
        ] {
            assert_eq!(
                plain(r, 99, s, g, [0; 46], None).unwrap_err(),
                "effect_or_constraint"
            );
        }
        let weapon = Eligible {
            kind: [2, 8, 17],
            slots: 3 << 14,
            ..HEAD
        };
        assert_eq!(
            plain(weapon, 99, 0, base, [0; 46], None).unwrap_err(),
            "weapon_mismatch"
        );
        let damage = WeaponDamage {
            min: 90,
            max: 120,
            speed: 2.4,
            combat_dps: 43.75,
            tooltip_dps: 44.,
        };
        assert_eq!(
            plain(weapon, 99, 0, base, [0; 46], Some(damage))
                .unwrap()
                .weapon,
            Some((90, 120, 2.4, 43.75))
        );
    }

    #[test]
    fn never_split_stacks_or_merge_lots_with_the_same_stats() {
        let mut state = State::default();
        let stats = [1, 2, 3, 4, 5, 6];
        for i in 1..=512 {
            let a = Auction {
                id: i,
                item: Item {
                    id: 1,
                    ..Item::default()
                },
                buyout: Some(513 - i),
                quantity: 1 + (i % 3) as u32,
                bid: None,
                time_left: TimeLeft::Short,
            };
            let mut rule = HEAD;
            if i % 2 == 0 {
                rule.kind[2] = 5;
                rule.slots = 8;
            }
            let why = state.record(
                &a,
                rule,
                Plain {
                    level: 42,
                    stats,
                    weapon: None,
                },
            );
            if i % 3 == 0 {
                let index = usize::from(i % 2 == 0);
                assert_eq!(why, ["head", "chest"][index]);
                let row = state.slots[index].last().unwrap();
                assert_eq!((row.lot, row.price, row.stats), (i, 513 - i, stats));
            } else {
                assert_eq!(why, "unverified_quantity");
            }
        }
        assert_eq!(state.slots.map(|s| s.len()), [85, 85]);
        assert_eq!(
            (state.audit.ordinary[0], state.audit.ordinary[3]),
            (256, 256)
        );
        let mut counts = [0; 16];
        count_slots((3 << 14) | (3 << 9), &mut counts);
        assert_eq!(counts, [0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 1, 1]);
    }

    #[test]
    fn raw_intake() {
        let db = dbc::load(Path::new("data")).unwrap();
        let checks = levels::load(Path::new("data")).unwrap();
        let root = Path::new("../../apps/web/tests/auction/completion/fixtures");
        for (name, realm) in [("eu-20261225-0622", 1403), ("us-20261225-0018", 3676)] {
            let cat = Catalog::load(root, name).unwrap();
            assert!(collect(
                &cat,
                realm,
                MAX_COPPER + 1,
                &db,
                &checks,
                |_, _, _, _| panic!()
            )
            .is_err());
            let mut total = 0;
            let mut seen = std::collections::HashSet::new();
            let intake = collect(
                &cat,
                realm,
                MAX_COPPER,
                &db,
                &checks,
                |a, mask, status, values| {
                    total += 1;
                    if mask > 0 {
                        seen.insert(a.item.clone());
                    }
                    if matches!(status, "head" | "chest") {
                        assert_eq!(a.quantity, 1);
                        assert!(a.buyout.unwrap() <= MAX_COPPER);
                        assert_eq!(mask, if status == "head" { 1 } else { 8 });
                        assert!(values.unwrap().weapon.is_none());
                    }
                },
            )
            .unwrap();
            assert_eq!(seen.len(), intake.audit.distinct_inputs);
            assert_eq!(intake.receipt.rows, total);
            for (slot, rows) in ["head", "chest"].iter().zip(&intake.slots) {
                assert_eq!(rows.len(), intake.audit.reasons[slot]);
            }
            println!(
                "{name} {realm} {}",
                serde_json::to_string(&intake.audit).unwrap()
            );
        }
    }
}
