//! Head and chest for the checked Elkardia profile. Only independent plate
//! offers with no effects, set activations or uniqueness constraints qualify.
//! Stock, eligibility and realm identity must be checked by the importer.
use super::{
    analytical::Failure,
    elkardia,
    equipped::ItemStats,
    priority::Branch,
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
const EQUIPPED: [usize; 2] = [0, 3];

#[derive(Debug, PartialEq)]
pub enum Error {
    UnsupportedProfile,
    InvalidLot(u64),
    Selection(selection::Error<Failure>),
}

// Every public constructor uses the same pinned slot check as the actor.
// Lot zero and price zero are reserved for the equipped items.
fn prepare(actor: &StaticProfile, slots: &mut Slots, workers: usize) -> Result<(), Error> {
    if actor.candidate().build.level() != elkardia::LEVEL
        || actor.branch() != Branch::Thane
        || !actor.excluded_omnium().is_empty()
    {
        return Err(Error::UnsupportedProfile);
    }
    if workers == 0 {
        return Err(Error::Selection(selection::Error::ZeroWorkers));
    }
    let mut seen = BTreeSet::new();
    for (offers, i) in slots.iter_mut().zip(EQUIPPED) {
        for offer in offers.iter() {
            if offer.lot == 0 || offer.price == 0 || !seen.insert(offer.lot) {
                return Err(Error::InvalidLot(offer.lot));
            }
        }
        offers.push(Offer {
            lot: 0,
            price: 0,
            stats: elkardia::SLOTS[i].1.map(u32::from),
        });
    }
    Ok(())
}

fn variants(slots: &Slots, budget: u64) -> impl Iterator<Item = (u128, Row)> + '_ {
    let mut fixed = [0u32; 6];
    for (i, (_, row)) in elkardia::SLOTS.iter().enumerate() {
        if !EQUIPPED.contains(&i) {
            for (dst, src) in fixed.iter_mut().zip(row) {
                *dst += u32::from(*src);
            }
        }
    }
    pairs::disjoint(&slots[0], &slots[1], budget).map(move |group| {
        let [strength, armor, c, h, m, v] =
            std::array::from_fn(|i| group.stats[i] as f64 + f64::from(fixed[i]));
        (
            group.count,
            (
                group.cheapest,
                [ItemStats {
                    strength,
                    armor,
                    bonus_armor: 0.,
                    ratings: [c, h, m, v],
                }],
            ),
        )
    })
}

/// For diagnostics only. Materializes every distinct affordable stat vector.
pub fn exhaustive(
    actor: &StaticProfile,
    mut slots: Slots,
    budget: u64,
    workers: usize,
) -> Result<Market<'_>, Error> {
    prepare(actor, &mut slots, workers)?;
    let mut feasible = 0;
    let mut carts = variants(&slots, budget)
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
        indices: None,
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
    // Only the shortlist needs a mapping to the global price order.
    indices: Option<Vec<usize>>,
}
impl Market<'_> {
    /// Zero-based index among all distinct affordable carts in price/lot order.
    pub fn id(&self, local: usize) -> usize {
        self.indices.as_ref().map_or(local, |ids| ids[local])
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
    mut slots: Slots,
    budget: u64,
    workers: usize,
) -> Result<Market<'_>, Error> {
    prepare(actor, &mut slots, workers)?;
    let template = actor.candidate();
    let mut feasible = 0;
    let mut unique = 0;
    let mut equipped = None;
    let purchases = variants(&slots, budget).filter_map(|(n, row)| {
        feasible += n;
        unique += 1;
        if row.0.price == 0 {
            equipped = Some(row);
            None
        } else {
            Some(row)
        }
    });
    let best = selection::stream::top_five(
        purchases,
        workers,
        |row| row.0,
        |(_, items)| {
            template.build.static_priority(
                template.race,
                items,
                template.full_plate,
                template.weapons,
            )
        },
    )
    .map_err(Error::Selection)?;
    let mut carts = vec![equipped.expect("zero-cost equipped pair is always affordable")];
    carts.extend(best.into_iter().map(|r| r.value));
    carts.sort_unstable_by_key(|r| r.0);

    // Reconstruct stable IDs with a second merge, without another formula
    // evaluation or a table of all intermediate carts.
    let mut ids = vec![0; carts.len()];
    for group in pairs::disjoint(&slots[0], &slots[1], budget) {
        for (i, (cart, _)) in carts.iter().enumerate().skip(1) {
            ids[i] += usize::from(group.cheapest < *cart);
        }
    }
    Ok(Market {
        feasible,
        unique,
        template,
        workers,
        carts,
        indices: Some(ids),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::fury::{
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
            let scores = Candidate::static_priorities(&full.candidates(), 1).unwrap();
            let mut ids = (1..scores.len()).collect::<Vec<_>>();
            ids.sort_by(|&a, &b| scores[b].total_cmp(&scores[a]));
            ids.truncate(5);
            for slot in &mut slots {
                slot.reverse();
            }
            let actual = streamed(&actor, slots, budget, 1 + trial % 4).unwrap();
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
}
