//! Prepare a single (capture, realm, budget) once for an immutable set of
//! offers. The caller owns its lifetime and can discard it after one wave.
//! Eligibility and first-rejection counts are specific to the exact budget.
use crate::{
    catalog::{Catalog, Wearer},
    dbc::Tables,
    intake::{self, Audit, Intake},
    levels::Levels,
    snapshot::Receipt,
};
use retail_formulas::{
    fury::{
        plate::{self, Market, Slots},
        profile::StaticProfile,
    },
    selection::pairs::Offer,
};
use std::mem::{size_of, size_of_val};

pub struct Prepared {
    wearer: Wearer,
    realm: u32,
    budget: u64,
    receipt: Receipt,
    slots: [Box<[Offer<6>]>; 2],
    reasons: Box<[(&'static str, usize)]>,
    eligible: [usize; 16],
    ordinary: [usize; 16],
    distinct_inputs: usize,
}

impl Prepared {
    /// Resolve all physical variants before scoring any build. No per-lot
    /// trace or lookup table is kept once the auction has been processed.
    pub fn load(
        catalog: &Catalog,
        realm: u32,
        budget: u64,
        db: &Tables,
        levels: &Levels,
    ) -> Result<Self, String> {
        let input = intake::collect(catalog, realm, budget, db, levels, |_, _, _, _| {})?;
        Ok(Self::freeze(input, realm, budget, Wearer::BloodElf81))
    }

    /// The archive is verified once even when eligibility differs by race or
    /// level. Only the matching actor can use each resulting view.
    pub fn load_many(
        catalog: &Catalog,
        realm: u32,
        budget: u64,
        db: &Tables,
        levels: &Levels,
        wearers: &[Wearer],
    ) -> Result<Box<[Self]>, String> {
        let inputs = intake::collect_many(
            catalog,
            realm,
            budget,
            db,
            levels,
            wearers,
            |_, _, _, _, _| {},
        )?;
        Ok(inputs
            .into_iter()
            .map(|(wearer, input)| Self::freeze(input, realm, budget, wearer))
            .collect())
    }

    pub fn wearer(&self) -> Wearer {
        self.wearer
    }

    fn check(&self, actor: &StaticProfile) -> Result<(), plate::Error> {
        if Wearer::from_profile(actor) != Ok(self.wearer) {
            return Err(plate::Error::UnsupportedProfile);
        }
        Ok(())
    }

    fn freeze(input: Intake, realm: u32, budget: u64, wearer: Wearer) -> Self {
        let Intake {
            receipt,
            audit,
            slots,
        } = input;
        Self {
            wearer,
            realm,
            budget,
            receipt,
            slots: slots.map(Vec::into_boxed_slice),
            reasons: audit.reasons.into_iter().collect(),
            eligible: audit.eligible,
            ordinary: audit.ordinary,
            distinct_inputs: audit.distinct_inputs,
        }
    }

    pub fn realm(&self) -> u32 {
        self.realm
    }
    pub fn budget(&self) -> u64 {
        self.budget
    }
    pub fn receipt(&self) -> &Receipt {
        &self.receipt
    }

    /// The caller can serialize or discard these counters independently.
    pub fn audit(&self) -> Audit {
        Audit {
            reasons: self.reasons.iter().copied().collect(),
            eligible: self.eligible,
            ordinary: self.ordinary,
            distinct_inputs: self.distinct_inputs,
        }
    }

    /// Rust-owned payload including allocated capacity. Excludes allocator
    /// overhead, transient preparation, output and each worker's scratch.
    pub fn retained_bytes(&self) -> usize {
        size_of::<Self>()
            + size_of_val(&*self.reasons)
            + self.slots.iter().map(|s| size_of_val(&**s)).sum::<usize>()
            + self.receipt.digest.capacity()
            + self.receipt.region.capacity()
            + self.receipt.sources.capacity() * size_of::<String>()
            + self
                .receipt
                .sources
                .iter()
                .map(String::capacity)
                .sum::<usize>()
    }

    // The plate adapter appends each actor's equipped items. Reserve a
    // spare element so it never needs to grow either copied buffer.
    fn offers(&self) -> Slots {
        self.slots.each_ref().map(|rows| {
            let mut slot = Vec::with_capacity(rows.len() + 1);
            slot.extend_from_slice(rows);
            slot
        })
    }

    /// The approved profile and its talents control every score. No
    /// shortlist or DPS is cached across builds.
    pub fn streamed<'a>(
        &self,
        actor: &'a StaticProfile,
        workers: usize,
    ) -> Result<Market<'a>, plate::Error> {
        self.check(actor)?;
        plate::streamed(actor, self.offers(), self.budget, workers)
    }

    /// Diagnostics only. Retains every affordable distinct stat vector.
    pub fn exhaustive<'a>(
        &self,
        actor: &'a StaticProfile,
        workers: usize,
    ) -> Result<Market<'a>, plate::Error> {
        self.check(actor)?;
        plate::exhaustive(actor, self.offers(), self.budget, workers)
    }

    /// Explicit stat-only comparison. Caller must publish all excluded runes.
    pub fn streamed_stat_only<'a>(
        &self,
        actor: &'a StaticProfile,
        workers: usize,
    ) -> Result<Market<'a>, plate::Error> {
        self.streamed_with_priority(actor, workers, plate::Priority::Fixed)
    }

    /// Stat-only shortlist with a preselected scoring rule. The prepared
    /// lot cache is independent of both build and formula.
    pub fn streamed_with_priority<'a>(
        &self,
        actor: &'a StaticProfile,
        workers: usize,
        priority: plate::Priority,
    ) -> Result<Market<'a>, plate::Error> {
        self.check(actor)?;
        plate::streamed_with_priority(actor, self.offers(), self.budget, workers, priority)
    }

    pub fn exhaustive_stat_only<'a>(
        &self,
        actor: &'a StaticProfile,
        workers: usize,
    ) -> Result<Market<'a>, plate::Error> {
        self.check(actor)?;
        plate::exhaustive_stat_only(actor, self.offers(), self.budget, workers)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{dbc, intake::MAX_COPPER, levels};
    use retail_formulas::{
        fury::{
            profile::Control,
            rotation::hybrid::{Comparison, SlayerTiming},
        },
        selection::{pairs::Cart, requests},
    };
    use serde_json::{json, Value};
    use std::{fs, path::Path};

    const HERO: &str = include_str!("../../fury-poc/hero.simc");
    const FIXTURES: &str = "../../apps/web/tests/auction/completion/fixtures";
    const CHOICES: &str = "../../docs/gildra-engine/fury-rotation/hybrid/profile/choices";

    fn picks(m: &Market<'_>) -> Vec<(usize, Cart, u64)> {
        m.screen()
            .unwrap()
            .predictions()
            .map(|(i, x)| (m.id(i), m.cart(i), x.to_bits()))
            .collect()
    }

    fn assert_equipped(m: &Market<'_>, actor: &StaticProfile) {
        let c = m.candidates()[0];
        let expected = actor.candidate();
        assert_eq!(c.items.len(), 1);
        let stats = |s: retail_formulas::fury::equipped::ItemStats| {
            (s.strength, s.armor, s.bonus_armor, s.ratings)
        };
        assert_eq!(stats(c.items[0]), stats(expected.items[0]));
        assert_eq!(c.race, expected.race);
        assert!(std::ptr::eq(c.build, expected.build));
        for hand in 0..2 {
            assert!(std::ptr::eq(c.weapons[hand], expected.weapons[hand]));
        }
    }

    fn actors() -> [StaticProfile; 3] {
        [
            Control::Elkardia.load_static(HERO).unwrap(),
            Control::Mid1
                .load_static(include_str!("../../fury-poc/inputs/MID1.simc"))
                .unwrap(),
            Control::Mid2
                .load_static(include_str!("../../fury-poc/inputs/MID2.simc"))
                .unwrap(),
        ]
    }

    #[test]
    fn prevent_cross_wearer_reuse_even_with_the_same_level_or_no_purchases() {
        let actors = actors();
        for wearer in Wearer::ALL {
            let input = synthetic(Slots::default());
            let market = Prepared::freeze(input, 1, 0, wearer);
            assert_eq!(market.wearer(), wearer);
            for (i, actor) in actors.iter().enumerate() {
                for compute in [Prepared::streamed, Prepared::exhaustive] {
                    assert_eq!(
                        compute(&market, actor, 1).is_ok(),
                        i == wearer.index() && i != 2
                    );
                }
                for compute in [Prepared::streamed_stat_only, Prepared::exhaustive_stat_only] {
                    let result = compute(&market, actor, 1);
                    if i == wearer.index() {
                        let m = result.unwrap();
                        assert_eq!((m.feasible, m.unique, m.cart(0).lots), (1, 1, [0, 0]));
                        assert_equipped(&m, actor);
                    } else {
                        assert_eq!(result.err(), Some(plate::Error::UnsupportedProfile));
                    }
                }
            }
        }
    }

    #[test]
    #[cfg_attr(debug_assertions, ignore = "use release for the full input inventory")]
    fn raw_profile_market_dimensions() {
        let db = dbc::load(Path::new("data")).unwrap();
        let levels = levels::load(Path::new("data")).unwrap();
        let root = Path::new(FIXTURES);
        let actors = actors();
        let snapshots: std::collections::BTreeMap<String, Value> =
            serde_json::from_str(include_str!("../captures.json")).unwrap();
        let mut count = 0;
        for name in snapshots.keys() {
            let catalog = Catalog::load(root, name).unwrap();
            let manifest: Value =
                serde_json::from_slice(&fs::read(root.join(name).join("manifest.json")).unwrap())
                    .unwrap();
            for entry in manifest["files"].as_array().unwrap() {
                let Some(id) = entry["id"].as_u64() else {
                    continue;
                };
                let realm = u32::try_from(id).unwrap();
                let markets =
                    Prepared::load_many(&catalog, realm, MAX_COPPER, &db, &levels, &Wearer::ALL)
                        .unwrap();
                assert_eq!(markets.len(), 3);
                for (market, actor) in markets.iter().zip(&actors) {
                    let w = market.wearer();
                    let offers = market.slots.iter().map(|x| x.len()).sum::<usize>();
                    let full = market.exhaustive_stat_only(actor, 1).unwrap();
                    let short = market.streamed_stat_only(actor, 3).unwrap();
                    assert_eq!((full.unique, full.feasible), (short.unique, short.feasible));
                    assert_eq!(picks(&short), picks(&full));
                    assert_equipped(&full, actor);
                    println!(
                        "shape,{name},{realm},{w:?},{offers},{},{},{}",
                        full.feasible,
                        full.unique,
                        market.retained_bytes()
                    );
                    count += 1;
                }
            }
        }
        assert_eq!(count, 42);
    }

    fn synthetic(slots: Slots) -> Intake {
        let n = slots[0].len() + slots[1].len();
        let mut sources = Vec::with_capacity(11);
        let mut digest = String::with_capacity(140);
        digest.push_str(&"f".repeat(64));
        sources.push(digest.clone());
        let mut region = String::with_capacity(9);
        region.push_str("eu");
        let receipt = Receipt {
            region,
            sources,
            digest,
            rows: n,
        };
        let mut audit = Audit {
            distinct_inputs: n,
            ..Audit::default()
        };
        for (i, key, slot) in [(0, "head", 0), (1, "chest", 3)] {
            let count = slots[i].len();
            if count != 0 {
                audit.reasons.insert(key, count);
            }
            audit.eligible[slot] = count;
            audit.ordinary[slot] = count;
        }
        Intake {
            receipt,
            audit,
            slots,
        }
    }

    #[test]
    fn generated_jobs_keep_exact_receipts_costs_offers_and_rankings() {
        let actor = Control::Elkardia.load_static(HERO).unwrap();
        let mut seed = 0x5ca1_60a1u32;
        let mut next = || {
            seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
            seed >> 8
        };
        for realm in 1..=128 {
            let budget = u64::from(1 + next() % 20);
            let mut lot = 1000;
            let slots: Slots = std::array::from_fn(|_| {
                let mut offers = Vec::with_capacity(32);
                for _ in 0..next() % 15 {
                    lot += 1;
                    offers.push(Offer {
                        lot,
                        price: 1 + u64::from(next()) % budget,
                        stats: [15 + next() % 15, 30, 7, 6, 5, 4],
                    });
                }
                offers
            });
            let expected = plate::exhaustive(&actor, slots.clone(), budget, 1).unwrap();
            let input = synthetic(slots);
            let receipt = input.receipt.clone();
            let audit = serde_json::to_value(&input.audit).unwrap();
            let bytes = size_of::<Prepared>()
                + receipt.rows * size_of::<Offer<6>>()
                + input.audit.reasons.len() * size_of::<(&'static str, usize)>()
                + input.receipt.sources.capacity() * size_of::<String>()
                + input.receipt.digest.capacity()
                + input.receipt.region.capacity()
                + input.receipt.sources[0].capacity();
            let prepared = Prepared::freeze(input, realm, budget, Wearer::BloodElf81);
            assert_eq!(prepared.receipt(), &receipt);
            assert_eq!((prepared.realm(), prepared.budget()), (realm, budget));
            assert_eq!(serde_json::to_value(prepared.audit()).unwrap(), audit);
            assert_eq!(prepared.retained_bytes(), bytes);
            for slot in prepared.offers() {
                assert!(slot.capacity() > slot.len());
            }
            let short = prepared.streamed(&actor, 1).unwrap();
            let full = prepared.exhaustive(&actor, 1).unwrap();
            for actual in [&short, &full] {
                assert_eq!(
                    (actual.feasible, actual.unique),
                    (expected.feasible, expected.unique)
                );
                assert_eq!(picks(actual), picks(&expected));
            }
            assert_eq!(full.candidates().len(), expected.unique);
            assert_eq!(prepared.retained_bytes(), bytes);
            assert_eq!(serde_json::to_value(prepared.audit()).unwrap(), audit);
        }
    }

    #[test]
    fn prepared_offers_cannot_bypass_actor_or_worker_checks() {
        let p = Prepared::freeze(synthetic(Slots::default()), 1, 0, Wearer::BloodElf81);
        let actor = Control::Elkardia.load_static(HERO).unwrap();
        let blocked = Control::Elkardia
            .load_static(&format!("{HERO}\nomnium_talents=136822/136823:1"))
            .unwrap();
        for run in [Prepared::streamed, Prepared::exhaustive] {
            assert!(run(&p, &actor, 0).is_err());
            assert_eq!(
                run(&p, &blocked, 1).err(),
                Some(plate::Error::UnsupportedProfile)
            );
            let m = run(&p, &actor, 1).unwrap();
            assert_eq!((m.feasible, m.unique), (1, 1));
            assert!(picks(&m).is_empty());
        }
    }

    fn verify(m: Market<'_>, actor: &StaticProfile, workers: usize) -> Value {
        let screen = m.screen().unwrap();
        let frozen = screen
            .predictions()
            .map(|(i, v)| {
                let cart = m.cart(i);
                json!([m.id(i), cart.price, cart.lots, v])
            })
            .collect::<Vec<_>>();
        let config = Comparison {
            branch: actor.branch(),
            timing: SlayerTiming::M70,
            duration_us: 25_000_000,
            seed: 56_113,
            groups: 16,
            workers,
            batch_size: 6,
        };
        let mut check = screen.verify_paired(config, 2.).unwrap();
        let mut rounds = Vec::new();
        loop {
            let ranks = check
                .ranking()
                .iter()
                .map(|r| {
                    let (i, g) = r.against_pick.unwrap();
                    assert_eq!(frozen[0][0], m.id(i));
                    json!([
                        m.id(r.standing.index),
                        r.score.dps,
                        r.score.standard_error,
                        r.standing.gain_pct,
                        r.standing.standard_error_pp,
                        g.percent,
                        g.standard_error_pp
                    ])
                })
                .collect::<Vec<_>>();
            rounds.push(json!([
                check.seed(),
                check.groups(),
                check.unresolved(),
                ranks
            ]));
            if rounds.len() == 2 || !check.unresolved() {
                break;
            }
            check = check.confirm(64).unwrap();
        }
        json!({"feasible":m.feasible,"unique":m.unique,"frozen":frozen,"rounds":rounds})
    }

    fn raw_batch(shared: bool, workers: usize) -> Vec<Value> {
        let profiles = (0..4)
            .map(|id| {
                let text = if id == 0 {
                    HERO.to_owned()
                } else {
                    fs::read_to_string(format!("{CHOICES}/build{id}.simc")).unwrap()
                };
                Control::Elkardia.load_static(&text).unwrap()
            })
            .collect::<Vec<_>>();
        let db = dbc::load(Path::new("data")).unwrap();
        let levels = levels::load(Path::new("data")).unwrap();
        let mut out = Vec::new();
        for (name, realm, expected) in [
            ("eu-20261225-0622", 1403, 4301),
            ("us-20261225-0018", 3676, 758),
        ] {
            let catalog = Catalog::load(Path::new(FIXTURES), name).unwrap();
            let prepared =
                shared.then(|| Prepared::load(&catalog, realm, MAX_COPPER, &db, &levels).unwrap());
            if let Some(p) = &prepared {
                println!("payload {realm} {}", p.retained_bytes());
            }
            requests::ordered(
                profiles.len(),
                workers,
                2,
                |index, share| {
                    let actor = &profiles[index];
                    let market = if let Some(p) = &prepared {
                        p.streamed(actor, share).unwrap()
                    } else {
                        let raw = intake::collect(
                            &catalog,
                            realm,
                            MAX_COPPER,
                            &db,
                            &levels,
                            |_, _, _, _| {},
                        )
                        .unwrap();
                        plate::streamed(actor, raw.slots, MAX_COPPER, share).unwrap()
                    };
                    assert_eq!(market.unique, expected);
                    Ok::<_, ()>(verify(market, actor, share))
                },
                |i, result| {
                    println!("batch {realm} {i} {result}");
                    out.push(result);
                },
            )
            .unwrap();
        }
        assert_eq!(out.len(), 8);
        for builds in out.chunks_exact(4) {
            for i in 0..4 {
                for j in i + 1..4 {
                    assert_ne!(builds[i]["rounds"], builds[j]["rounds"]);
                }
            }
        }
        out
    }

    #[test]
    fn raw_reused_parallel() {
        raw_batch(true, 4);
    }

    #[test]
    fn raw_independent_parallel() {
        raw_batch(false, 4);
    }

    #[test]
    fn raw_reused_and_independent_builds_match_across_worker_counts() {
        assert_eq!(raw_batch(true, 4), raw_batch(false, 1));
    }

    #[test]
    fn raw_budget_boundary_and_unknown_realm() {
        let catalog = Catalog::load(Path::new(FIXTURES), "us-20261225-0018").unwrap();
        let db = dbc::load(Path::new("data")).unwrap();
        let levels = levels::load(Path::new("data")).unwrap();
        let load = |realm, budget| Prepared::load(&catalog, realm, budget, &db, &levels);
        assert!(load(1403, MAX_COPPER).is_err());
        assert!(load(3676, MAX_COPPER + 1).is_err());
        let actor = Control::Elkardia.load_static(HERO).unwrap();
        for (budget, expected) in [(0, 1), (10_000_000, 465), (MAX_COPPER, 758)] {
            let prepared = load(3676, budget).unwrap();
            let raw =
                intake::collect(&catalog, 3676, budget, &db, &levels, |_, _, _, _| {}).unwrap();
            assert_eq!(prepared.receipt(), &raw.receipt);
            assert_eq!(prepared.budget(), budget);
            assert_eq!(
                serde_json::to_value(prepared.audit()).unwrap(),
                serde_json::to_value(raw.audit).unwrap()
            );
            assert_eq!(prepared.streamed(&actor, 1).unwrap().unique, expected);
        }
    }
}
