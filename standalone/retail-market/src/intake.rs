//! Resolve every eligible physical variant once and retain each lot's price.
//! Only plain plate in the two supported slots reaches the shortlist.
use crate::{
    catalog::{Catalog, Eligible, Wearer},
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
    pub(crate) stats: [u32; 6],
    /// Minimum, maximum, seconds per swing and unrounded combat DPS.
    pub(crate) weapon: Option<(u32, u32, f64, f64)>,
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

pub(crate) fn resolve(
    db: &Tables,
    levels: &Levels,
    item: &Item,
    rule: Eligible,
    conversion: NativeConversion,
    player_level: u8,
) -> Resolution {
    let (b, s, g) = db.resolve_for(item, player_level)?;
    if [b.class, b.subclass, b.inventory] != rule.kind {
        return Err("catalog_mismatch");
    }
    let level = b.scaling.level;
    if !(1..=1000).contains(&level) || b.scaling.required > player_level {
        return Err("required_level");
    }
    levels.check_for(item, i32::from(level), player_level)?;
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
    trace: impl FnMut(&Auction, u16, &'static str, Option<Plain>),
) -> Result<Intake, String> {
    collect_for(
        catalog,
        realm,
        budget,
        db,
        levels,
        Wearer::BloodElf81,
        trace,
    )
}

pub fn collect_for(
    catalog: &Catalog,
    realm: u32,
    budget: u64,
    db: &Tables,
    levels: &Levels,
    wearer: Wearer,
    mut trace: impl FnMut(&Auction, u16, &'static str, Option<Plain>),
) -> Result<Intake, String> {
    let mut result = collect_many(
        catalog,
        realm,
        budget,
        db,
        levels,
        &[wearer],
        |_, a, mask, why, item| trace(a, mask, why, item),
    )?;
    Ok(result.pop().unwrap().1)
}

// After race and faction checks the same physical variant has the same
// stat allocation for every Fury build at one character level. Store failures
// as well as successes, but charge each wearer's distinct count only once.
const _: () = assert!(Wearer::SUPPORTED.len() <= u64::BITS as usize);
struct Cached {
    result: Resolution,
    seen: u64,
}

#[derive(Default)]
struct Variants(HashMap<Item, Cached>);
impl Variants {
    fn lookup(
        &mut self,
        item: &Item,
        wearer: Wearer,
        audit: &mut Audit,
        resolve: impl FnOnce() -> Resolution,
    ) -> Resolution {
        let c = match self.0.get_mut(item) {
            Some(c) => c,
            None => self.0.entry(item.clone()).or_insert_with(|| Cached {
                result: resolve(),
                seen: 0,
            }),
        };
        let bit = 1u64 << wearer.index();
        if c.seen & bit == 0 {
            c.seen |= bit;
            audit.distinct_inputs += 1;
        }
        c.result
    }
}

/// One authenticated auction stream per (capture, realm, budget). Classify
/// each wearer separately. No trace or market may be published as complete
/// until the entire input and all accounting totals have passed.
pub(crate) fn collect_many(
    catalog: &Catalog,
    realm: u32,
    budget: u64,
    db: &Tables,
    levels: &Levels,
    wearers: &[Wearer],
    mut trace: impl FnMut(Wearer, &Auction, u16, &'static str, Option<Plain>),
) -> Result<Vec<(Wearer, Intake)>, String> {
    if budget > MAX_COPPER {
        return Err("price exceeds variant coverage".into());
    }
    let conversion = NativeConversion::for_spec(72).ok_or("unknown spec")?;
    let mut caches = BTreeMap::new();
    let active = Wearer::SUPPORTED
        .into_iter()
        .filter(|w| wearers.contains(w))
        .map(|wearer| {
            caches
                .entry(wearer.level())
                .or_insert_with(Variants::default);
            (wearer, State::default())
        })
        .collect::<Vec<_>>();
    if active.is_empty() {
        return Err("missing wearer".into());
    }
    let (receipt, states) =
        catalog.collect_supported(realm, budget, active, |states, a, rules| {
            for (wearer, state) in states.iter_mut() {
                let rule = rules.decision(*wearer);
                let mask = rule.map_or(0, |r| r.slots);
                let mut allocation = None;
                let status = match rule {
                    Err(why) => why,
                    Ok(rule) => {
                        count_slots(mask, &mut state.audit.eligible);
                        let level = wearer.level();
                        let variants = caches.get_mut(&level).unwrap();
                        let result = variants.lookup(&a.item, *wearer, &mut state.audit, || {
                            resolve(db, levels, &a.item, rule, conversion, level)
                        });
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
                trace(*wearer, &a, mask, status, allocation);
            }
        })?;
    states
        .into_iter()
        .map(|(wearer, State { audit, slots })| {
            if audit.reasons.values().sum::<usize>() != receipt.rows {
                return Err("incomplete accounting".into());
            }
            Ok((
                wearer,
                Intake {
                    receipt: receipt.clone(),
                    audit,
                    slots,
                },
            ))
        })
        .collect()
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
    fn one_lookup_per_physical_variant_but_counts_are_per_wearer() {
        let mut cache = Variants::default();
        let mut audits: [Audit; 3] = std::array::from_fn(|_| Audit::default());
        let mut seen: [std::collections::HashSet<_>; 3] =
            std::array::from_fn(|_| Default::default());
        let mut calls = 0;
        for i in 0..2048 {
            let item = Item {
                id: 121004,
                context: i % 7,
                bonus_lists: vec![6654, 1719 + (i % 11)],
                ..Item::default()
            };
            for wearer in [Wearer::Dwarf90, Wearer::Pandaren90] {
                let k = wearer.index();
                if (wearer == Wearer::Dwarf90 && i % 7 == 3)
                    || (wearer == Wearer::Pandaren90 && i % 11 == 8)
                {
                    continue;
                }
                let expected = if item.context == 1 {
                    Err("unsupported")
                } else {
                    Ok(Plain {
                        level: 42,
                        stats: [item.bonus_lists[1] as u32; 6],
                        weapon: None,
                    })
                };
                let actual = cache.lookup(&item, wearer, &mut audits[k], || {
                    calls += 1;
                    expected
                });
                assert_eq!(actual.map(|p| p.stats), expected.map(|p| p.stats));
                seen[k].insert(item.clone());
                assert_eq!(audits[k].distinct_inputs, seen[k].len());
            }
        }
        assert_eq!(calls, 76);
        assert_eq!(audits.map(|a| a.distinct_inputs), [0, 70, 66]);
    }

    #[test]
    fn level_requirement_is_checked_before_stat_effects() {
        let db = dbc::load(Path::new("data")).unwrap();
        let levels = levels::load(Path::new("data")).unwrap();
        let rule = Eligible {
            kind: [4, 0, 12],
            slots: 3 << 11,
            ..HEAD
        };
        let item = Item {
            id: 245750,
            ..Item::default()
        };
        let check = |p| {
            resolve(
                &db,
                &levels,
                &item,
                rule,
                NativeConversion::for_spec(72).unwrap(),
                p,
            )
            .unwrap_err()
        };
        assert_eq!(check(81), "required_level");
        assert_ne!(check(90), "required_level");
        assert_eq!(check(0), "unsupported_player_level");
        assert_eq!(check(91), "unsupported_player_level");
    }

    #[test]
    #[cfg_attr(debug_assertions, ignore = "use release for the archived lot pass")]
    fn raw_mixed_intake() {
        use sha2::{Digest, Sha256};
        let db = dbc::load(Path::new("data")).unwrap();
        let checks = levels::load(Path::new("data")).unwrap();
        let root = Path::new("../../apps/web/tests/auction/completion/fixtures");
        let snapshots: BTreeMap<String, serde_json::Value> =
            serde_json::from_str(include_str!("../captures.json")).unwrap();
        let mut counts = [0usize; 3];
        let mut rows = 0;
        let mut cases = 0;
        for name in snapshots.keys() {
            let catalog = Catalog::load(root, name).unwrap();
            let manifest: serde_json::Value = serde_json::from_slice(
                &std::fs::read(root.join(name).join("manifest.json")).unwrap(),
            )
            .unwrap();
            for entry in manifest["files"].as_array().unwrap() {
                let Some(id) = entry["id"].as_u64() else {
                    continue;
                };
                let realm = u32::try_from(id).unwrap();
                let mut digests: [Sha256; 3] = std::array::from_fn(|_| Sha256::new());
                let mut processed = [0usize; 3];
                let mut wearers = Wearer::ALL.to_vec();
                wearers.reverse();
                wearers.push(Wearer::Pandaren90);
                let mixed = collect_many(
                    &catalog,
                    realm,
                    MAX_COPPER,
                    &db,
                    &checks,
                    &wearers,
                    |w, a, mask, why, p| {
                        processed[w.index()] += 1;
                        serde_json::to_writer(&mut digests[w.index()], &(a.id, mask, why, p))
                            .unwrap();
                    },
                )
                .unwrap();
                assert_eq!(mixed.len(), 3);
                rows += mixed[0].1.receipt.rows;
                cases += 1;
                for (w, input) in mixed {
                    let k = w.index();
                    let mut digest = Sha256::new();
                    let mut single = State::default();
                    let mut known = std::collections::HashSet::new();
                    let conversion = NativeConversion::for_spec(72).unwrap();
                    let (receipt, ()) = catalog
                        .collect_for(w, realm, MAX_COPPER, (), |_, a, r| {
                            let mut plain = None;
                            let why = match r {
                                Err(reason) => reason,
                                Ok(rule) => {
                                    known.insert(a.item.clone());
                                    match resolve(
                                        &db,
                                        &checks,
                                        &a.item,
                                        rule,
                                        conversion,
                                        w.level(),
                                    ) {
                                        Err(reason) => reason,
                                        Ok(item) => {
                                            plain = Some(item);
                                            single.record(&a, rule, item)
                                        }
                                    }
                                }
                            };
                            serde_json::to_writer(
                                &mut digest,
                                &(a.id, r.map_or(0, |t| t.slots), why, plain),
                            )
                            .unwrap();
                        })
                        .unwrap();
                    assert_eq!(input.receipt, receipt);
                    assert_eq!(processed[k], receipt.rows);
                    assert_eq!(input.audit.distinct_inputs, known.len());
                    let hash = digest.finalize();
                    assert_eq!(digests[k].clone().finalize(), hash);
                    let heads = input.slots[0].len();
                    let chests = input.slots[1].len();
                    counts[k] += heads + chests;
                    let req = input
                        .audit
                        .reasons
                        .get("required_level")
                        .copied()
                        .unwrap_or(0);
                    println!(
                        "row,{name},{realm},{w:?},{},{},{req},{heads},{chests},{hash:x}",
                        receipt.rows,
                        known.len()
                    );
                }
            }
        }
        assert_eq!((cases, rows), (14, 428022));
        assert_eq!(counts[0], 1350);
        assert!(counts[1] > counts[0] && counts[2] > counts[0], "{counts:?}");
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

#[cfg(test)]
mod identities {
    use super::*;

    #[test]
    fn every_view_has_its_own_visit_even_after_the_sixteenth() {
        // Use the same level-independent rejection to exercise the entire
        // mask in one cache. The normal level split could hide aliasing.
        let mut cache = Variants::default();
        let mut order = Wearer::SUPPORTED;
        let mut audits: [Audit; Wearer::SUPPORTED.len()] =
            std::array::from_fn(|_| Audit::default());
        let mut seen = std::collections::BTreeSet::new();
        let mut state = 0x1742_6819_u32;
        let mut resolved = 0;
        for round in 0..256 {
            let item = Item {
                id: 121004,
                context: round % 7,
                ..Item::default()
            };
            for i in (1..order.len()).rev() {
                state = state.wrapping_mul(1664525).wrapping_add(1013904223);
                order.swap(i, (state >> 8) as usize % (i + 1));
            }
            for (position, w) in order.into_iter().enumerate() {
                if round > 0 && position % 5 == 0 {
                    continue;
                }
                let audit = &mut audits[w.index()];
                let previous = audit.distinct_inputs;
                let fresh = seen.insert((w, item.context));
                let outcome = cache.lookup(&item, w, audit, || {
                    resolved += 1;
                    Err("effect_or_constraint")
                });
                assert_eq!(outcome.unwrap_err(), "effect_or_constraint");
                assert_eq!(
                    audit.distinct_inputs,
                    previous + usize::from(fresh),
                    "{w:?} round {round}"
                );
            }
        }
        assert_eq!(resolved, 7);
        assert!(audits.iter().all(|audit| audit.distinct_inputs == 7));
    }

    #[test]
    fn shared_resolution_preserves_late_wearer_counts_and_level_keys() {
        let mut caches = BTreeMap::<u8, Variants>::new();
        let mut counts: [Audit; Wearer::SUPPORTED.len()] =
            std::array::from_fn(|_| Audit::default());
        let mut calls = 0;
        for iteration in 0..64 {
            for w in Wearer::SUPPORTED.into_iter().rev() {
                let item = Item {
                    id: 121004,
                    context: iteration % 8,
                    ..Item::default()
                };
                let cache = caches.entry(w.level()).or_default();
                let audit = &mut counts[w.index()];
                let result = cache.lookup(&item, w, audit, || {
                    calls += 1;
                    if item.context == 0 {
                        Err("unsupported")
                    } else {
                        Ok(Plain {
                            level: w.level().into(),
                            stats: [0; 6],
                            weapon: None,
                        })
                    }
                });
                if item.context == 0 {
                    assert_eq!(result.unwrap_err(), "unsupported");
                } else {
                    assert_eq!(result.unwrap().level, u16::from(w.level()));
                }
                assert_eq!(
                    audit.distinct_inputs,
                    usize::try_from(iteration + 1).unwrap().min(8)
                );
            }
        }
        assert_eq!(calls, 16);
    }

    #[test]
    fn single_raw_capture_serves_every_requested_profile_once() {
        let path = std::path::Path::new("data");
        let db = crate::dbc::load(path).unwrap();
        let levels = crate::levels::load(path).unwrap();
        let catalog = Catalog::load(
            std::path::Path::new("../../apps/web/tests/auction/completion/fixtures"),
            "us-20261225-0018",
        )
        .unwrap();
        let mut active = Wearer::SUPPORTED.to_vec();
        active.reverse();
        active.push(Wearer::Goblin90);
        let mut visited = [0; Wearer::SUPPORTED.len()];
        let results = collect_many(
            &catalog,
            1151,
            MAX_COPPER,
            &db,
            &levels,
            &active,
            |w, _, _, _, _| visited[w.index()] += 1,
        )
        .unwrap();
        assert_eq!(visited, [10258; Wearer::SUPPORTED.len()]);
        assert_eq!(results.len(), Wearer::SUPPORTED.len());
        for (i, (w, data)) in results.into_iter().enumerate() {
            assert_eq!(w, Wearer::SUPPORTED[i]);
            assert_eq!(data.audit.reasons.values().sum::<usize>(), 10258);
            assert!(data.audit.distinct_inputs > 0);
            let expected = if w.level() == 81 { 12 } else { 16 };
            assert_eq!(
                data.slots.iter().map(Vec::len).sum::<usize>(),
                expected,
                "{w:?}"
            );
        }
    }
}
