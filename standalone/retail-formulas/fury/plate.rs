//! Head and chest for a checked Fury profile. Only independent plate
//! offers with no effects, set activations or uniqueness constraints qualify.
//! Stock, eligibility and realm identity must be checked by the importer.
use super::{
    analytical::Failure,
    equipped::ItemStats,
    profile::StaticProfile,
    rotation::hybrid::{Candidate, Equipment, GearScreen},
};
use crate::selection::{
    self,
    pairs::{self, Cart, Offer},
};
use std::collections::BTreeSet;

/// Head then chest, without the equipped items. Six stat columns in order
/// are strength, armor, crit, haste, mastery and versatility.
pub type Slots = [Vec<Offer<6>>; 2];
type Row = (Cart, [ItemStats; 1]);
const EQUIPPED: [&str; 2] = ["head", "chest"];

#[derive(Debug, PartialEq)]
pub enum Error {
    UnsupportedProfile,
    InvalidLot(u64),
    Selection(selection::Error<Failure>),
}

fn reject_omnium(actor: &StaticProfile) -> Result<(), Error> {
    if !actor.excluded_omnium().is_empty() {
        return Err(Error::UnsupportedProfile);
    }
    Ok(())
}

// Keep the unchanged slots, including bonus armor, exactly as imported.
// Both current slots and both replacements must be plate so that changing
// either piece preserves the actor's armor specialization.
fn prepare(actor: &StaticProfile, slots: &mut Slots, workers: usize) -> Result<ItemStats, Error> {
    let candidate = actor.candidate();
    if !candidate.full_plate {
        return Err(Error::UnsupportedProfile);
    }
    let mut fixed = candidate.items[0];
    if workers == 0 {
        return Err(Error::Selection(selection::Error::ZeroWorkers));
    }
    let mut seen = BTreeSet::new();
    for (offers, name) in slots.iter_mut().zip(EQUIPPED) {
        let stats = actor.plain_slot(name).ok_or(Error::UnsupportedProfile)?;
        fixed.strength -= f64::from(stats[0]);
        fixed.armor -= f64::from(stats[1]);
        for (rating, &value) in fixed.ratings.iter_mut().zip(&stats[2..]) {
            *rating -= f64::from(value);
        }
        for offer in offers.iter() {
            if offer.lot == 0 || offer.price == 0 || !seen.insert(offer.lot) {
                return Err(Error::InvalidLot(offer.lot));
            }
        }
        offers.push(Offer {
            lot: 0,
            price: 0,
            stats,
        });
    }
    Ok(fixed)
}

fn variants(
    slots: &Slots,
    budget: u64,
    fixed: ItemStats,
) -> impl Iterator<Item = (u128, Row)> + '_ {
    pairs::disjoint(&slots[0], &slots[1], budget).map(move |group| {
        let stats = group.stats;
        (
            group.count,
            (
                group.cheapest,
                [ItemStats {
                    strength: fixed.strength + stats[0] as f64,
                    armor: fixed.armor + stats[1] as f64,
                    bonus_armor: fixed.bonus_armor,
                    ratings: std::array::from_fn(|i| fixed.ratings[i] + stats[i + 2] as f64),
                }],
            ),
        )
    })
}

/// For diagnostics only. Materializes every distinct affordable stat vector.
pub fn exhaustive(
    actor: &StaticProfile,
    slots: Slots,
    budget: u64,
    workers: usize,
) -> Result<Market<'_>, Error> {
    reject_omnium(actor)?;
    exhaustive_stat_only(actor, slots, budget, workers)
}

/// Same as [`exhaustive`] with explicit consent to omit the runes
/// listed in [`StaticProfile::excluded_omnium`]. Report those exclusions.
pub fn exhaustive_stat_only(
    actor: &StaticProfile,
    mut slots: Slots,
    budget: u64,
    workers: usize,
) -> Result<Market<'_>, Error> {
    let fixed = prepare(actor, &mut slots, workers)?;
    let mut feasible = 0;
    let mut carts = variants(&slots, budget, fixed)
        .map(|(n, row)| {
            feasible += n;
            row
        })
        .collect::<Vec<_>>();
    carts.sort_unstable_by_key(|r| r.0);
    Ok(Market {
        feasible,
        unique: carts.len(),
        carts,
        shortlist: None,
        template: actor.candidate(),
        workers,
    })
}

/// Local index zero is always equipped. Local indices from predictions,
/// standings and paired references map to the same cart for every round.
pub struct Market<'a> {
    /// Affordable combinations, including equipped and equivalent offers.
    pub feasible: u128,
    /// Distinct affordable stat vectors, including equipped.
    pub unique: usize,
    template: Candidate<'a>,
    workers: usize,
    carts: Vec<Row>,
    // Global price rank and original priority for up to five purchases.
    // Includes an unscored placeholder at local zero for the equipped pair.
    shortlist: Option<Vec<(usize, f64)>>,
}
impl Market<'_> {
    /// Zero-based index among all distinct affordable carts in price/lot order.
    pub fn id(&self, local: usize) -> usize {
        self.shortlist.as_ref().map_or(local, |ids| ids[local].0)
    }
    pub fn cart(&self, local: usize) -> Cart {
        self.carts[local].0
    }

    /// Retained inputs for exhaustive diagnostics, including equipped.
    pub fn candidates(&self) -> Vec<Candidate<'_>> {
        self.carts
            .iter()
            .map(|(_, items)| Candidate {
                items,
                ..self.template
            })
            .collect()
    }

    /// Bind the finalists to this actor. Persist predictions() before calling
    /// verify_paired. If unresolved(), persist that round before confirm().
    pub fn screen(&self) -> Result<GearScreen<'_>, Error> {
        if let Some(scores) = &self.shortlist {
            return self
                .template
                .screen_choices(self.carts.len() - 1, 1, |i| {
                    let items = &self.carts[i + 1].1;
                    Ok((
                        scores[i + 1].1,
                        Candidate {
                            items,
                            ..self.template
                        },
                    ))
                })
                .map_err(Error::Selection);
        }
        self.template
            .screen_gear(&self.carts[1..], self.workers, |(_, items)| {
                Ok(Equipment {
                    items,
                    full_plate: self.template.full_plate,
                    weapons: self.template.weapons,
                })
            })
            .map_err(Error::Selection)
    }
}

/// Keep only the best five purchases and the equipped baseline.
pub fn streamed(
    actor: &StaticProfile,
    slots: Slots,
    budget: u64,
    workers: usize,
) -> Result<Market<'_>, Error> {
    reject_omnium(actor)?;
    streamed_stat_only(actor, slots, budget, workers)
}

/// Same as [`streamed`] with explicit consent to omit the runes
/// listed in [`StaticProfile::excluded_omnium`]. Report those exclusions.
pub fn streamed_stat_only(
    actor: &StaticProfile,
    slots: Slots,
    budget: u64,
    workers: usize,
) -> Result<Market<'_>, Error> {
    streamed_with_priority(actor, slots, budget, workers, Priority::Fixed)
}

/// Formula for ordering purchases only. Neither mode changes verification.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Priority {
    Fixed,
    Enrage,
}

/// Same stat-only scope and exclusion contract as [`streamed_stat_only`].
/// Select a single ordering rule before consuming any offers.
pub fn streamed_with_priority(
    actor: &StaticProfile,
    mut slots: Slots,
    budget: u64,
    workers: usize,
    priority: Priority,
) -> Result<Market<'_>, Error> {
    let fixed = prepare(actor, &mut slots, workers)?;
    let template = actor.candidate();
    let score = match priority {
        Priority::Fixed => super::Fury::static_priority,
        Priority::Enrage => super::Fury::enrage_priority,
    };
    let mut feasible = 0;
    let mut unique = 0;
    let mut equipped = None;
    let purchases = variants(&slots, budget, fixed).filter_map(|(n, row)| {
        feasible += n;
        unique += 1;
        if row.0.price == 0 {
            equipped = Some(row);
            None
        } else {
            Some(row)
        }
    });
    let mut best = selection::stream::top_five(
        purchases,
        workers,
        |row| row.0,
        |(_, items)| {
            score(
                template.build,
                template.race,
                items,
                template.full_plate,
                template.weapons,
            )
        },
    )
    .map_err(Error::Selection)?;
    let mut carts = vec![equipped.expect("zero-cost equipped pair is always affordable")];
    best.sort_unstable_by_key(|r| r.value.0);
    let mut shortlist = vec![(0, 0.); 1 + best.len()];
    for (i, pick) in best.into_iter().enumerate() {
        shortlist[i + 1].1 = pick.priority;
        carts.push(pick.value);
    }

    // Reconstruct stable IDs with a second merge, without another formula
    // evaluation or a table of all intermediate carts.
    for group in pairs::disjoint(&slots[0], &slots[1], budget) {
        for (i, (cart, _)) in carts.iter().enumerate().skip(1) {
            shortlist[i].0 += usize::from(group.cheapest < *cart);
        }
    }
    Ok(Market {
        feasible,
        unique,
        template,
        workers,
        carts,
        shortlist: Some(shortlist),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::fury::{
        elkardia,
        profile::Control,
        rotation::hybrid::{Comparison, SlayerTiming},
    };

    const HERO: &str = include_str!("../../fury-poc/hero.simc");
    fn offer(lot: u64, price: u64, strength: u32) -> Offer<6> {
        Offer {
            lot,
            price,
            stats: [strength, 30, 7, 6, 5, 4],
        }
    }

    #[test]
    fn rejects_invalid_lots_even_outside_budget_and_unsupported_runes() {
        let actor = Control::Elkardia.load_static(HERO).unwrap();
        let other = Control::Elkardia
            .load_static(&format!("{HERO}\nomnium_talents=136822/136823:1"))
            .unwrap();
        let good = offer(1, 3, 25);
        for run in [streamed, exhaustive] {
            for bad in [offer(0, 5, 25), offer(2, 0, 25), offer(1, 7, 33)] {
                assert_eq!(
                    run(&actor, [vec![good], vec![bad]], 0, 1).err(),
                    Some(Error::InvalidLot(bad.lot))
                );
            }
            assert_eq!(
                run(&actor, Slots::default(), 0, 0).err(),
                Some(Error::Selection(selection::Error::ZeroWorkers))
            );
            assert_eq!(
                run(&other, Slots::default(), 0, 1).err(),
                Some(Error::UnsupportedProfile)
            );
        }
        for run in [streamed_stat_only, exhaustive_stat_only] {
            let market = run(&other, Slots::default(), 0, 1).unwrap();
            assert_eq!(market.unique, 1);
            assert_eq!(other.excluded_omnium().len(), 2);
            assert_eq!(
                run(&other, [vec![good], vec![good]], 0, 1).err(),
                Some(Error::InvalidLot(1))
            );
        }
    }

    #[test]
    fn each_replacement_subtracts_only_its_equipped_slot() {
        let actor = Control::Elkardia.load_static(HERO).unwrap();
        let slots = [vec![offer(10, 4, 33)], vec![offer(11, 6, 29)]];
        let market = streamed(&actor, slots, 10, 1).unwrap();
        let [base] = elkardia::GEAR;
        let expected = [
            ([0, 0], [0, 0, 0, 0, 0, 0]),
            ([10, 0], [11, -20, -14, -17, 5, 4]),
            ([0, 11], [7, -36, -16, -15, 5, 4]),
            ([10, 11], [18, -56, -30, -32, 10, 8]),
        ];
        assert_eq!(market.carts.len(), expected.len());
        for (i, (lots, delta)) in expected.into_iter().enumerate() {
            let (cart, [item]) = market.carts[i];
            assert_eq!(cart.lots, lots);
            let [s, a, c, h, m, v] = delta.map(f64::from);
            assert_eq!(
                (item.strength, item.armor),
                (base.strength + s, base.armor + a)
            );
            assert_eq!(
                item.ratings,
                std::array::from_fn(|j| base.ratings[j] + [c, h, m, v][j])
            );
            assert_eq!(item.bonus_armor, base.bonus_armor);
        }
    }

    #[test]
    fn generated_shortlists_agree_with_full_sort_and_price_ids() {
        let actor = Control::Elkardia.load_static(HERO).unwrap();
        let mut state = 0x7d52_9eed_u32;
        let mut next = || {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            state >> 8
        };
        for trial in 0..64 {
            let mut lot = 0;
            let mut slots: Slots = std::array::from_fn(|_| {
                (0..next() % 15)
                    .map(|_| {
                        lot += 1;
                        offer(lot, 1 + u64::from(next() % 7), 15 + next() % 13)
                    })
                    .collect()
            });
            let budget = u64::from(next() % 15);
            let full = exhaustive(&actor, slots.clone(), budget, 1).unwrap();
            for slot in &mut slots {
                slot.reverse();
            }
            for priority in [Priority::Fixed, Priority::Enrage] {
                let scores = match priority {
                    Priority::Fixed => Candidate::static_priorities(&full.candidates(), 1),
                    Priority::Enrage => Candidate::enrage_priorities(&full.candidates(), 1),
                }
                .unwrap();
                let mut ids = (1..scores.len()).collect::<Vec<_>>();
                ids.sort_by(|&a, &b| scores[b].total_cmp(&scores[a]));
                ids.truncate(5);
                let actual =
                    streamed_with_priority(&actor, slots.clone(), budget, 1 + trial % 4, priority)
                        .unwrap();
                assert_eq!(
                    (actual.feasible, actual.unique),
                    (full.feasible, full.unique)
                );
                assert_eq!(actual.carts.len(), 1 + ids.len());
                assert_eq!(actual.id(0), 0);
                let screen = actual.screen().unwrap();
                let best: Vec<_> = screen
                    .predictions()
                    .map(|(i, s)| (actual.id(i), actual.cart(i), s))
                    .collect();
                let expected: Vec<_> = ids.iter().map(|&i| (i, full.cart(i), scores[i])).collect();
                assert_eq!(best, expected);
            }
        }
    }

    #[test]
    fn paired_rounds_keep_the_frozen_reference_and_equipped() {
        let actor = Control::Elkardia.load_static(HERO).unwrap();
        let slots = [
            (1..=8).map(|i| offer(i, i, 30 + i as u32)).collect(),
            vec![],
        ];
        let market = streamed(&actor, slots, u64::MAX, 2).unwrap();
        let screen = market.screen().unwrap();
        let frozen: Vec<_> = screen.predictions().map(|(i, _)| market.id(i)).collect();
        assert_eq!(frozen, [8, 7, 6, 5, 4]);
        let config = Comparison {
            branch: actor.branch(),
            timing: SlayerTiming::M70,
            duration_us: 25_000_000,
            seed: 56_113,
            groups: 8,
            workers: 2,
            batch_size: 6,
        };
        let mut check = screen.verify_paired(config, 2.).unwrap();
        for groups in [8, 32] {
            if groups != config.groups {
                check = check.confirm(groups).unwrap();
                assert_ne!(check.seed(), config.seed);
            }
            assert_eq!(check.groups(), groups);
            let mut ids: Vec<_> = check
                .ranking()
                .iter()
                .map(|row| {
                    assert_eq!(market.id(row.against_pick.unwrap().0), frozen[0]);
                    market.id(row.standing.index)
                })
                .collect();
            ids.sort_unstable();
            assert_eq!(ids, [0, 4, 5, 6, 7, 8]);
        }
    }

    #[test]
    fn exact_dispatch_still_requires_full_validation() {
        for (name, control) in [
            ("Fury81", Control::Elkardia),
            ("MID1_Warrior_Fury", Control::Mid1),
            ("MID2_Warrior_Fury", Control::Mid2),
        ] {
            for field in [
                format!("warrior={name}"),
                format!(" warrior = \"{name}\" # warrior=bad"),
            ] {
                let source = format!("# warrior=other\r\n{field}\r\n");
                let selected = Control::identify(&source).unwrap();
                assert_eq!(selected, control);
                assert!(selected.load_static(&source).is_err());
                assert_eq!(Control::identify(&format!("{source}warrior={name}")), None);
            }
            for malformed in [
                format!("warrior={name}1"),
                format!("other_warrior={name}"),
                format!("warrior=\"{name}"),
                format!("warrior={name}\""),
            ] {
                assert_eq!(Control::identify(&malformed), None);
            }
        }
        let stale = HERO.replace("id=154029", "id=154030");
        assert!(Control::identify(&stale)
            .unwrap()
            .load_static(&stale)
            .is_err());
    }

    #[test]
    fn generated_carts_match_fresh_sums_of_all_sixteen_items() {
        use crate::{fury::tree::MID, stock::profile, SLOT_NAMES};
        use std::{collections::BTreeMap, fmt::Write};
        let mut seed = 0x9a71_2b6du32;
        let mut next = || {
            seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
            seed >> 8
        };
        for (name, race) in [
            ("MID1_Warrior_Fury", "pandaren"),
            ("MID2_Warrior_Fury", "dwarf"),
        ] {
            let stock = profile(name).unwrap();
            let mut input =
                format!("warrior={name}\nlevel=90\nrace={race}\nspec=fury\ntalents={MID}\n");
            for item in stock.items.iter().rev() {
                writeln!(input, "{}={}", SLOT_NAMES[item.slot], item.encoded).unwrap();
            }
            let actor = Control::identify(&input)
                .unwrap()
                .load_static(&input)
                .unwrap();
            assert!(actor.plain_slot("legs").is_none()); // carries 27 bonus armor
            assert!(actor.plain_slot("other").is_none());
            for trial in 0..48 {
                let mut lot = 0;
                let slots: Slots = std::array::from_fn(|_| {
                    (0..next() % 8)
                        .map(|_| {
                            lot += 1;
                            Offer {
                                lot,
                                price: 1 + u64::from(next() % 8),
                                stats: std::array::from_fn(|_| next() % 310),
                            }
                        })
                        .collect()
                });
                let budget = u64::from(next() % 17);
                let mut feasible = 0;
                let mut expected = BTreeMap::<[u64; 7], Cart>::new();
                // Rebuild every affordable loadout from its original stock
                // rows without consulting profile allocations or stat deltas.
                for head in std::iter::once(None).chain(slots[0].iter().map(Some)) {
                    for chest in std::iter::once(None).chain(slots[1].iter().map(Some)) {
                        let price = [head, chest].into_iter().flatten().map(|o| o.price).sum();
                        if price > budget {
                            continue;
                        }
                        feasible += 1;
                        let cart = Cart {
                            price,
                            lots: [head, chest].map(|o| o.map_or(0, |v| v.lot)),
                        };
                        let mut total = [0; 7];
                        for item in stock.items {
                            let replacement = match SLOT_NAMES[item.slot] {
                                "head" => head,
                                "chest" => chest,
                                _ => None,
                            };
                            let stats = if let Some(o) = replacement {
                                let [s, a, c, h, m, v] = o.stats;
                                [s, a, c, h, m, v, 0].map(u64::from)
                            } else {
                                [0, 36, 27, 28, 29, 30, 37]
                                    .map(|i| u64::try_from(item.stats[i]).unwrap())
                            };
                            for (sum, v) in total.iter_mut().zip(stats) {
                                *sum += v;
                            }
                        }
                        expected
                            .entry(total)
                            .and_modify(|v| *v = (*v).min(cart))
                            .or_insert(cart);
                    }
                }
                let mut rows = expected
                    .into_iter()
                    .map(|(stats, cart)| (cart, stats))
                    .collect::<Vec<_>>();
                rows.sort_unstable();
                let full = exhaustive(&actor, slots.clone(), budget, 1).unwrap();
                let short = streamed(&actor, slots, budget, 1 + trial % 4).unwrap();
                let scores = Candidate::static_priorities(&full.candidates(), 1).unwrap();
                let mut ids = (1..scores.len()).collect::<Vec<_>>();
                ids.sort_by(|&a, &b| scores[b].total_cmp(&scores[a]));
                ids.truncate(5);
                assert_eq!(
                    short
                        .screen()
                        .unwrap()
                        .predictions()
                        .map(|(i, _)| short.id(i))
                        .collect::<Vec<_>>(),
                    ids
                );
                for market in [&full, &short] {
                    assert_eq!((market.feasible, market.unique), (feasible, rows.len()));
                    for (i, candidate) in market.candidates().into_iter().enumerate() {
                        let (cart, total) = rows[market.id(i)];
                        assert_eq!(market.cart(i), cart);
                        let [item] = candidate.items else { panic!() };
                        let [c, h, m, v] = item.ratings;
                        assert_eq!(
                            [item.strength, item.armor, c, h, m, v, item.bonus_armor],
                            total.map(|n| n as f64)
                        );
                        assert_eq!(candidate.race, race);
                        assert_eq!(item.bonus_armor, 27.);
                        for (weapon, index) in candidate.weapons.into_iter().zip([14, 15]) {
                            assert!(std::ptr::eq(
                                weapon,
                                stock.items[index].weapon.as_ref().unwrap()
                            ));
                        }
                    }
                }
            }
        }
    }
}
