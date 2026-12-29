//! Reservation model for the five pinned captures and the stat-only plate
//! picker. These are allowances for live buffers, not an operating-system
//! RSS limit. See docs/gildra-engine/fury-rotation/hybrid/reservations.
use crate::{catalog::Wearer, intake::MAX_COPPER};
use retail_formulas::selection::{pairs::Offer, requests::Memory};
use std::{collections::BTreeSet, mem::size_of};

const KIB: usize = 1024;
const MIB: usize = 1024 * KIB;
pub const MAX_WORKERS: usize = 8;
const TABLES: usize = 48 * MIB; // DBC, independent levels and lazy formula tables.
const WORKER: usize = 2 * MIB; // Stack and dispatch allowance across the whole queue.
const CATALOG: usize = 2 * MIB; // Retained decisions, not the temporary DB2 records.
const PROFILE: usize = 256 * KIB;
const OUTPUT: usize = 16 * KIB; // Per-job metadata, queue, and retained summary.
const RECEIPT: usize = 8 * KIB;
const SCRATCH: usize = 32 * MIB;
const CONTROL_ROW: usize = 4 * KIB; // Full diagnostic rows, including JSON values.

// (capture, realm, raw rows, decoded bytes, [(offers, sums); 5]).
// The first three entries retain the exact pinned sets in Wearer::ALL order,
// including their baseline. The last two hold maxima across all supported races
// at levels 81 and 90. Those count only two-purchase sums because there is
// no known baseline. The complete census runs in tests, never on a request.
// Tightening MAX_COPPER cannot introduce another offer or pair.
#[rustfmt::skip]
const SHAPES: &[(&str,u32,usize,usize,[(usize,usize); 5])] = &[
    ("eu-20261224",      1925, 15140,  2721864, [( 36,  128), ( 40,  182), ( 40,  182), ( 36,  103), ( 40,  153)]),
    ("eu-20261224",      1403, 60178, 11152095, [(275, 4589), (342, 6018), (344, 6028), (277, 4437), (344, 5848)]),
    ("eu-20261225-0022", 1925, 15112,  2710559, [( 36,  128), ( 40,  182), ( 40,  182), ( 36,  103), ( 40,  153)]),
    ("eu-20261225-0022", 1403, 60802, 11299741, [(280, 4589), (349, 6092), (351, 6102), (282, 4437), (351, 5921)]),
    ("eu-20261225-0622", 1925, 14446,  2560230, [( 38,  158), ( 41,  189), ( 41,  189), ( 38,  131), ( 41,  159)]),
    ("eu-20261225-0622", 1403, 57644, 10636584, [(272, 4301), (341, 5730), (343, 5740), (274, 4154), (343, 5565)]),
    ("us-20261225",       127, 24215,  4416160, [( 77,  589), ( 85,  673), ( 85,  673), ( 77,  535), ( 88,  704)]),
    ("us-20261225",      3693, 19309,  3668500, [( 17,   61), ( 20,   85), ( 20,   85), ( 17,   43), ( 20,   64)]),
    ("us-20261225",      1151, 10265,  1826310, [( 12,   19), ( 16,   30), ( 16,   30), ( 12,   10), ( 16,   18)]),
    ("us-20261225-0018",  127, 22894,  4145619, [( 74,  543), ( 82,  625), ( 82,  625), ( 74,  491), ( 85,  655)]),
    ("us-20261225-0018", 3693, 18971,  3617399, [( 16,   52), ( 19,   74), ( 19,   74), ( 16,   35), ( 19,   54)]),
    ("us-20261225-0018", 1151, 10258,  1808138, [( 12,   19), ( 16,   30), ( 16,   30), ( 12,   10), ( 16,   18)]),
    ("us-20261225-0018",   11, 41593,  7437647, [( 73,  429), ( 85,  541), ( 85,  541), ( 73,  374), ( 85,  478)]),
    ("us-20261225-0018", 3676, 57195, 10401877, [(132,  758), (162, 1123), (162, 1123), (132,  674), (162, 1025)]),
];

fn shape(capture: &str, realm: u32, wearer: Wearer) -> Option<(usize, usize, usize, usize)> {
    SHAPES
        .iter()
        .find(|r| (r.0, r.1) == (capture, realm))
        .and_then(|r| {
            let index = if Wearer::ALL.contains(&wearer) {
                wearer.index()
            } else {
                match wearer.level() {
                    81 => 3,
                    90 => 4,
                    _ => return None,
                }
            };
            let &(offers, sums) = r.4.get(index)?;
            Some((r.2, r.3, offers, sums))
        })
}

/// Maximum offer count excluding equipped items and distinct affordable
/// stat sums including the equipped baseline.
pub fn bounds(capture: &str, realm: u32) -> Result<(usize, usize), String> {
    bounds_for(capture, realm, Wearer::BloodElf81)
}
pub fn bounds_for(capture: &str, realm: u32, wearer: Wearer) -> Result<(usize, usize), String> {
    bounds_with_equipment(capture, realm, wearer, false)
}

// Every affordable pair is covered by the pinned or per-level count.
// Replacing the baseline adds at most one sum per single purchase, plus the
// new baseline itself. Neither a smaller budget nor removing owned lots can
// enlarge the two-purchase set. Only valid for these two independent slots.
fn sum_cap(wearer: Wearer, offers: usize, sums: usize, changed: bool) -> usize {
    // An independent wearer never has a pinned baseline. Fund all possible
    // singles even when a caller uses bounds_for or for_party without flags.
    if changed || !Wearer::ALL.contains(&wearer) {
        sums + offers + 1
    } else {
        sums
    }
}

pub fn bounds_with_equipment(
    capture: &str,
    realm: u32,
    wearer: Wearer,
    changed: bool,
) -> Result<(usize, usize), String> {
    shape(capture, realm, wearer)
        .map(|(_, _, offers, sums)| (offers, sum_cap(wearer, offers, sums, changed)))
        .ok_or_else(|| format!("no reserved dimensions for {capture}/{realm}"))
}

fn archive_bytes(rows: usize, raw: usize) -> usize {
    2 * MIB + raw.next_power_of_two() + rows.next_power_of_two() * 384
}

#[derive(Debug)]
pub struct Plan {
    profiles: usize,
    // The legacy constructor reserves N copies of one unchanged elf.
    // The party constructors store one ordered entry per profile.
    profile_pattern: Box<[(Wearer, bool)]>,
    source_shared_bytes: usize,
    limit_bytes: usize,
    shared_bytes: usize,
    request_bytes: Vec<usize>,
    captures: usize,
    markets: usize,
    prepared_bytes: usize,
}

impl Plan {
    /// Compatibility path for level-81 builds of the original profile.
    /// Each tuple describes one actor's request. The catalog belongs to
    /// the capture and the prepared offers belong to the exact market key.
    /// No table, input archive or profile data is loaded for this check.
    pub fn new(
        jobs: &[(&str, u32, u64)],
        profiles: usize,
        exhaustive: bool,
        workers: usize,
        limit_bytes: usize,
    ) -> Result<Self, String> {
        Self::reserve(
            jobs,
            profiles,
            &[Wearer::BloodElf81],
            None,
            exhaustive,
            workers,
            limit_bytes,
        )
    }

    /// Reject unbounded profile lists before reading or decoding the first file.
    pub fn check_profiles(count: usize, limit_bytes: usize) -> Result<(), String> {
        if count == 0 || count > limit_bytes / PROFILE {
            return Err("unfunded profile list".into());
        }
        Ok(())
    }

    /// The caller orders jobs by market, then actor. Keep one reservation per
    /// job but charge the retained views only once per distinct market.
    pub fn for_party(
        jobs: &[(&str, u32, u64)],
        wearers: &[Wearer],
        exhaustive: bool,
        workers: usize,
        limit_bytes: usize,
    ) -> Result<Self, String> {
        Self::reserve(
            jobs,
            wearers.len(),
            wearers,
            None,
            exhaustive,
            workers,
            limit_bytes,
        )
    }

    /// One flag per profile in CLI order, including repeated wearers.
    /// The caller sets it whenever the pinned gear has been replaced.
    pub fn for_equipment(
        jobs: &[(&str, u32, u64)],
        wearers: &[Wearer],
        changed: &[bool],
        exhaustive: bool,
        workers: usize,
        limit_bytes: usize,
    ) -> Result<Self, String> {
        if changed.len() != wearers.len() {
            return Err("equipment flags do not match profile count".into());
        }
        Self::reserve(
            jobs,
            wearers.len(),
            wearers,
            Some(changed),
            exhaustive,
            workers,
            limit_bytes,
        )
    }

    /// Validate the profile allowance, the prepared wearer views and each
    /// job's baseline flag before allocating a source index. Repeated jobs
    /// for the same profiles do not reserve additional profiles.
    pub(crate) fn check_equipment(
        &self,
        supplied: impl ExactSizeIterator<Item = (Wearer, bool)>,
    ) -> Result<(), &'static str> {
        if supplied.len() != self.profiles
            || !supplied
                .enumerate()
                .all(|(i, entry)| self.profile_pattern[i % self.profile_pattern.len()] == entry)
        {
            return Err("equipment requests do not match reserved profiles");
        }
        Ok(())
    }

    /// Preflight one serial source scan before loading any market catalogs
    /// or prepared views. This covers one Catalog::collect_all pass without
    /// per-variant caches. Drop the source before opening the next one.
    pub fn check_source(&self, name: &str, realm: u32) -> Result<(), String> {
        // Raw dimensions are common to every wearer. Unknown sources cannot
        // use the conservative fallback for an ordinary failed job.
        let (rows, raw, _, _) = shape(name, realm, Wearer::BloodElf81)
            .ok_or_else(|| format!("unknown equipment source {name}/{realm}"))?;
        let source_bytes = CATALOG + SCRATCH.max(archive_bytes(rows, raw));
        if source_bytes > self.limit_bytes - self.source_shared_bytes {
            return Err(format!("unfunded equipment source {name}/{realm}"));
        }
        Ok(())
    }

    fn reserve(
        jobs: &[(&str, u32, u64)],
        profiles: usize,
        wearers: &[Wearer],
        changed: Option<&[bool]>,
        exhaustive: bool,
        workers: usize,
        limit_bytes: usize,
    ) -> Result<Self, String> {
        if workers == 0 || workers > MAX_WORKERS {
            return Err("reservation requires 1..=8 workers".into());
        }
        if jobs.is_empty() || profiles == 0 {
            return Err("empty market batch or profile list".into());
        }
        Self::check_profiles(profiles, limit_bytes)?;
        if !jobs.len().is_multiple_of(wearers.len())
            || jobs
                .chunks_exact(wearers.len())
                .any(|block| block.iter().any(|key| key != &block[0]))
        {
            return Err("incomplete or misordered market jobs".into());
        }
        let mut shared_bytes = TABLES + workers * WORKER;
        for (count, bytes) in [(profiles, PROFILE), (jobs.len(), OUTPUT)] {
            shared_bytes = count
                .checked_mul(bytes)
                .and_then(|n| shared_bytes.checked_add(n))
                .ok_or("reservation size overflow")?;
        }
        // Reject excessively long queues before even allocating the plan.
        if shared_bytes > limit_bytes {
            return Err(format!(
                "shared reservation {shared_bytes} exceeds limit {limit_bytes}"
            ));
        }
        let source_shared_bytes = shared_bytes;
        let mut captures = BTreeSet::new();
        let mut markets = BTreeSet::new();
        let mut prepared_bytes = 0usize;
        let mut request_bytes = Vec::with_capacity(jobs.len());
        let distinct = Wearer::SUPPORTED
            .into_iter()
            .filter(|w| wearers.contains(w))
            .collect::<Vec<_>>();
        let extra_levels = distinct
            .iter()
            .map(|w| w.level())
            .collect::<BTreeSet<_>>()
            .len()
            - 1;
        for (i, &(name, realm, copper)) in jobs.iter().enumerate() {
            if copper > MAX_COPPER {
                return Err("price exceeds variant coverage".into());
            }
            // Unknown inputs fail at the normal catalog or manifest boundary.
            // Reserve the largest supported dimensions until that check, so
            // an input error cannot skip an earlier request in a funded queue.
            let wearer = wearers[i % wearers.len()];
            let fallback = (
                65536,
                16 * MIB,
                512,
                if wearer.level() == 81 { 4608 } else { 6144 },
            );
            let (rows, raw, offers, sums) = shape(name, realm, wearer).unwrap_or(fallback);
            let modified = changed.is_some_and(|flags| flags[i % wearers.len()]);
            let sums = sum_cap(wearer, offers, sums, modified);
            if captures.insert(name) {
                shared_bytes = shared_bytes
                    .checked_add(CATALOG)
                    .ok_or("catalog size overflow")?;
            }
            if markets.insert((name, realm, copper)) {
                for &w in &distinct {
                    let offers = shape(name, realm, w).unwrap_or(fallback).2;
                    let bytes = RECEIPT + offers * size_of::<Offer<6>>();
                    prepared_bytes = prepared_bytes
                        .checked_add(bytes)
                        .ok_or("prepared size overflow")?;
                }
            }
            // Transient catalog parsing, raw intake and solving run in
            // sequence. Cover old/new Vec capacities, bonuses and modifiers
            // during growth, with a scratch floor for catalogs and solving.
            let intake = archive_bytes(rows, raw);
            let extra = if exhaustive { sums * CONTROL_ROW } else { 0 };
            // The thread that wins initialization can own all active level
            // caches. Reserve their growth even for the first job alone.
            let extra_cache = extra_levels * rows.next_power_of_two() * 384;
            request_bytes.push(SCRATCH.max(intake + extra_cache) + extra);
        }
        let plan = Self {
            profiles,
            profile_pattern: wearers
                .iter()
                .enumerate()
                .map(|(i, &wearer)| (wearer, changed.is_some_and(|flags| flags[i])))
                .collect(),
            source_shared_bytes,
            limit_bytes,
            shared_bytes: shared_bytes
                .checked_add(prepared_bytes)
                .ok_or("reservation size overflow")?,
            request_bytes,
            captures: captures.len(),
            markets: markets.len(),
            prepared_bytes,
        };
        plan.memory()
            .validate()
            .map_err(|e| format!("invalid memory reservation: {e:?}"))?;
        Ok(plan)
    }
    pub fn memory(&self) -> Memory<'_> {
        Memory {
            limit_bytes: self.limit_bytes,
            shared_bytes: self.shared_bytes,
            request_bytes: &self.request_bytes,
        }
    }
    pub fn captures(&self) -> usize {
        self.captures
    }
    pub fn markets(&self) -> usize {
        self.markets
    }
    pub fn prepared_bytes(&self) -> usize {
        self.prepared_bytes
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use retail_formulas::selection::requests;
    use std::{
        collections::HashSet,
        path::Path,
        sync::atomic::{AtomicUsize, Ordering::SeqCst},
    };

    const EU: (&str, u32, u64) = ("eu-20261225-0622", 1403, MAX_COPPER);
    const US: (&str, u32, u64) = ("us-20261225", 1151, 0);

    #[test]
    fn preflight_checks_every_reservation_and_all_input_limits() {
        let jobs = [US, EU];
        let plan = Plan::new(&jobs, 1, false, 8, 128 * MIB).unwrap();
        let memory = plan.memory();
        assert_eq!(memory.request_bytes, &[32 * MIB, 42 * MIB]);
        let exact = memory.shared_bytes + 42 * MIB;
        Plan::new(&jobs, 1, false, 8, exact).unwrap();
        let err = Plan::new(&jobs, 1, false, 8, exact - 1).unwrap_err();
        assert!(err.contains("index: 1"));
        for (actors, workers, limit) in [
            (0, 1, 128 * MIB),
            (1, 0, 128 * MIB),
            (1, 9, 128 * MIB),
            (1, 1, 0),
            (usize::MAX, 1, usize::MAX),
        ] {
            assert!(Plan::new(&jobs, actors, false, workers, limit).is_err());
        }
        assert!(Plan::new(&[], 1, false, 1, usize::MAX).is_err());
        assert!(Plan::new(&[(EU.0, EU.1, MAX_COPPER + 1)], 1, false, 1, usize::MAX).is_err());
        for (snapshot, realm) in [(US.0, EU.1), ("unknown", EU.1)] {
            assert!(bounds(snapshot, realm).is_err());
            let reserved = Plan::new(&[(snapshot, realm, 0)], 1, true, 1, usize::MAX).unwrap();
            assert_eq!(reserved.memory().request_bytes, &[60 * MIB]);
        }
    }

    #[test]
    fn variable_budgets_reserve_different_market_payloads_but_share_catalogs() {
        let other = (EU.0, EU.1, EU.2 - 1);
        let jobs = [EU, EU, other, (EU.0, 1925, 0), US];
        let plan = Plan::new(&jobs, 2, true, 8, 256 * MIB).unwrap();
        assert_eq!(plan.captures(), 2);
        assert_eq!(plan.markets(), 4);
        let prepared = 4 * 8192 + (272 * 2 + 38 + 12) * size_of::<Offer<6>>();
        assert_eq!(plan.prepared_bytes(), prepared);
        let shared = 68 * MIB + 512 * KIB + jobs.len() * 16 * KIB + prepared;
        assert_eq!(plan.memory().shared_bytes, shared);
        let budgets = plan.memory().request_bytes;
        assert_eq!(budgets[0], 42 * MIB + 4301 * 4096);
        assert_eq!(budgets[1], budgets[0]);
        assert_eq!(budgets[2], budgets[0]);
        assert_eq!(budgets[3], 32 * MIB + 158 * 4096);
        assert_eq!(budgets[4], 32 * MIB + 19 * 4096);
    }

    #[test]
    fn generated_plans_agree_with_distinct_keys_and_plain_accumulation() {
        let mut seed = 0x451c30u32;
        let mut draw = || {
            seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
            (seed >> 8) as usize
        };
        for _ in 0..128 {
            let count = 1 + draw() % 48;
            let workers = 1 + draw() % 8;
            let actors = 1 + draw() % 4;
            let mut captures = HashSet::new();
            let mut markets = HashSet::new();
            let mut bytes = 0;
            let mut jobs = Vec::new();
            let mut expected = Vec::new();
            let full = draw() % 2 == 0;
            for _ in 0..count {
                let (name, realm, rows, raw, views) = SHAPES[draw() % SHAPES.len()];
                let (offers, sums) = views[0];
                let job = (name, realm, MAX_COPPER - (draw() % 3) as u64);
                jobs.push(job);
                captures.insert(name);
                if markets.insert(job) {
                    bytes += 8192 + size_of::<Offer<6>>() * offers;
                }
                assert_eq!(bounds(name, realm), Ok((offers, sums)));
                let round = |n: usize| {
                    let mut r = 1;
                    while r < n {
                        r *= 2;
                    }
                    r
                };
                let base = 32.max(2 + (round(rows) * 384 + round(raw)) / MIB);
                expected.push(base * MIB + usize::from(full) * 4096 * sums);
            }
            let plan = Plan::new(&jobs, actors, full, workers, 256 * MIB).unwrap();
            assert_eq!(plan.markets(), markets.len());
            assert_eq!(plan.captures(), captures.len());
            assert_eq!(plan.prepared_bytes(), bytes);
            assert_eq!(
                plan.memory().shared_bytes,
                (48 + 2 * workers + 2 * captures.len()) * MIB
                    + actors * 262144
                    + count * 16384
                    + bytes
            );
            assert_eq!(plan.memory().request_bytes, expected);
        }
    }

    #[test]
    fn mixed_queues_cover_distinct_wearers_levels_and_ordered_control_rows() {
        use Wearer::*;
        let jobs = [EU, EU, EU, EU, US, US, US, US, EU, EU, EU, EU];
        let party = [Dwarf90, BloodElf81, Pandaren90, Dwarf90];
        assert!(Plan::check_profiles(usize::MAX, usize::MAX).is_err());
        assert!(Plan::check_profiles(2, 2 * PROFILE - 1).is_err());
        assert!(Plan::check_profiles(2, 2 * PROFILE).is_ok());
        let plan =
            |j: &[(&str, u32, u64)], p: &[Wearer], limit| Plan::for_party(j, p, true, 8, limit);
        assert!(plan(&jobs, &[], 256 * MIB).is_err());
        // Keep the first block valid so its order cannot mask a partial tail.
        assert!(plan(&jobs[..5], &party, 256 * MIB).is_err());
        assert!(plan(&jobs[1..], &party, 256 * MIB).is_err());
        assert!(plan(&jobs[1..9], &party, 256 * MIB).is_err());
        let mixed = plan(&jobs, &party, 256 * MIB).unwrap();
        let same = plan(
            &jobs[..4],
            &[Dwarf90, Pandaren90, Pandaren90, Dwarf90],
            256 * MIB,
        )
        .unwrap();
        assert_eq!(mixed.markets(), 2);
        assert_eq!(
            mixed.prepared_bytes(),
            6 * 8192 + (272 + 341 + 343 + 12 + 16 + 16) * size_of::<Offer<6>>()
        );
        assert_eq!(
            same.prepared_bytes(),
            2 * 8192 + (341 + 343) * size_of::<Offer<6>>()
        );
        let costs = |base: usize, sums: [usize; 4]| sums.map(|s| base * MIB + s * 4096);
        let eu = costs(66, [5740, 4301, 5730, 5740]);
        let us = costs(32, [30, 19, 30, 30]);
        assert_eq!(mixed.memory().request_bytes, &[eu, us, eu].concat());
        assert_eq!(
            same.memory().request_bytes,
            &costs(42, [5740, 5730, 5730, 5740])
        );
        let min = mixed.memory().shared_bytes + eu[0];
        assert!(plan(&jobs, &party, min - 1).is_err());
        assert!(plan(&jobs, &party, min).is_ok());
        // Every nonempty ordered subset with replacement up to four actors.
        for n in 1..=4 {
            for mut key in 0..3usize.pow(n) {
                let profile = (0..n)
                    .map(|_| {
                        let w = Wearer::ALL[key % 3];
                        key /= 3;
                        w
                    })
                    .collect::<Vec<_>>();
                let p = plan(&jobs[..n as usize], &profile, 256 * MIB).unwrap();
                let mut retained = 0;
                for (i, w) in Wearer::ALL.into_iter().enumerate() {
                    if profile.contains(&w) {
                        retained += 8192 + size_of::<Offer<6>>() * [272, 341, 343][i];
                    }
                }
                let levels =
                    if profile.contains(&BloodElf81) && profile.iter().any(|w| *w != BloodElf81) {
                        66
                    } else {
                        42
                    };
                assert_eq!(p.prepared_bytes(), retained);
                for (i, w) in profile.iter().enumerate() {
                    let sums = match w {
                        BloodElf81 => 4301,
                        Pandaren90 => 5730,
                        Dwarf90 => 5740,
                        _ => unreachable!("three controls only"),
                    };
                    assert_eq!(p.memory().request_bytes[i], levels * MIB + sums * 4096);
                }
            }
        }
    }

    #[test]
    fn serial_sources_exclude_market_residency_and_fit_exactly() {
        let party = [Wearer::Dwarf90, Wearer::BloodElf81];
        let plan =
            |limit| Plan::for_equipment(&[US; 2], &party, &[true; 2], false, 8, limit).unwrap();
        let base = 64 * MIB + 2 * (256 + 16) * KIB;
        let exact = base + (2 + 42) * MIB;
        let p = plan(exact);
        let short = plan(exact - 1);
        for _ in 0..2 {
            p.check_source(EU.0, EU.1).unwrap();
            assert!(short.check_source(EU.0, EU.1).is_err());
            short.check_source(US.0, US.1).unwrap();
        }
        // A 7 MiB realm with 41,593 rows needs 34 MiB of scratch,
        // independent of the number of levels in the downstream jobs.
        let medium = ("us-20261225-0018", 11);
        let exact = base + (2 + 34) * MIB;
        plan(exact).check_source(medium.0, medium.1).unwrap();
        assert!(plan(exact - 1).check_source(medium.0, medium.1).is_err());
        for (capture, realm) in [("unknown", EU.1), (EU.0, US.1), (US.0, 0)] {
            assert!(p.check_source(capture, realm).is_err());
            assert!(bounds_with_equipment(capture, realm, party[0], true).is_err());
        }
    }

    #[test]
    fn equipment_flags_match_actors_and_fund_every_diagnostic_row() {
        let party = [Wearer::Dwarf90; 2];
        let plan = |jobs: &[(&str, u32, u64)], flags: &[bool], limit| {
            Plan::for_equipment(jobs, &party, flags, true, 8, limit)
        };
        let jobs = [EU, EU, US, US];
        for flags in [&[][..], &[true], &[true; 3], &[true; 4]] {
            assert!(plan(&jobs, flags, 256 * MIB).is_err());
        }
        let flags = [false, true];
        assert!(plan(&jobs[..3], &flags, 256 * MIB).is_err());
        assert!(plan(&jobs[1..3], &flags, 256 * MIB).is_err());
        let p = plan(&jobs, &flags, 256 * MIB).unwrap();
        let exact = p.memory().shared_bytes + 42 * MIB + (5740 + 343 + 1) * 4096;
        plan(&jobs, &flags, exact).unwrap();
        assert!(plan(&jobs, &flags, exact - 1).is_err());
        assert_eq!(p.memory().request_bytes[0], 42 * MIB + 5740 * 4096);
        assert_eq!(p.memory().request_bytes[2], 32 * MIB + 30 * 4096);
        assert_eq!(p.memory().request_bytes[3], 32 * MIB + (30 + 16 + 1) * 4096);
        assert!(Plan::for_equipment(&[], &[], &[], true, 8, 256 * MIB).is_err());
    }

    #[test]
    fn generated_equipment_orders_preserve_shared_views_and_streaming_cost() {
        // Every sequence of one to four wearers, with both baseline flags.
        let mut count = 0;
        for n in 1..=4 {
            let jobs = [EU, US]
                .into_iter()
                .flat_map(|job| std::iter::repeat_n(job, n))
                .collect::<Vec<_>>();
            for mut key in 0..6usize.pow(n as u32) {
                let (party, flags): (Vec<_>, Vec<_>) = (0..n)
                    .map(|_| {
                        let choice = key % 6;
                        key /= 6;
                        (Wearer::ALL[choice / 2], choice % 2 == 1)
                    })
                    .unzip();
                for full in [false, true] {
                    let pinned = Plan::for_party(&jobs, &party, full, 8, 256 * MIB).unwrap();
                    let p = Plan::for_equipment(&jobs, &party, &flags, full, 8, 256 * MIB).unwrap();
                    assert_eq!(p.memory().shared_bytes, pinned.memory().shared_bytes);
                    assert_eq!(p.prepared_bytes(), pinned.prepared_bytes());
                    for (i, &(name, realm, _)) in jobs.iter().enumerate() {
                        let w = party[i % n];
                        let changed = flags[i % n];
                        let (offers, sums) = bounds_for(name, realm, w).unwrap();
                        let extra = if changed { offers + 1 } else { 0 };
                        assert_eq!(
                            bounds_with_equipment(name, realm, w, changed),
                            Ok((offers, sums + extra))
                        );
                        let more = if full { extra * 4096 } else { 0 };
                        assert_eq!(
                            p.memory().request_bytes[i],
                            pinned.memory().request_bytes[i] + more
                        );
                    }
                }
                count += 1;
            }
        }
        assert_eq!(count, 1554);
    }

    #[test]
    fn two_slot_bound_is_attainable_when_both_original_items_are_offered() {
        // Each old single purchase is also a pair and so is the old baseline.
        let sums = |base: [u32; 2]| {
            let mut found = HashSet::new();
            for head in [1, 2, base[0]] {
                for chest in [10, 20, 30, base[1]] {
                    found.insert(head + chest);
                }
            }
            found.len()
        };
        assert_eq!(sums([1, 10]), 6);
        assert_eq!(sums([100, 1000]), 12);
        assert_eq!(
            sum_cap(Wearer::BloodElf81, 5, sums([1, 10]), true),
            sums([100, 1000])
        );
    }

    #[test]
    fn raw_caps_cover_independent_baselines_on_all_three_wearers() {
        use crate::{catalog::Catalog, dbc, intake, levels};
        let root = Path::new("../../apps/web/tests/auction/completion/fixtures");
        let db = dbc::load(Path::new("data")).unwrap();
        let checks = levels::load(Path::new("data")).unwrap();
        let inputs = |name, realm| {
            intake::collect_many(
                &Catalog::load(root, name).unwrap(),
                realm,
                MAX_COPPER,
                &db,
                &checks,
                &Wearer::ALL,
                |_, _, _, _, _| {},
            )
            .unwrap()
        };
        let source = inputs(US.0, US.1);
        let mut seen = 0;
        for &(name, realm, _, _, _) in SHAPES {
            let p = Plan::for_equipment(
                &[(name, realm, MAX_COPPER); 3],
                &Wearer::ALL,
                &[true; 3],
                true,
                8,
                256 * MIB,
            )
            .unwrap();
            p.check_source(US.0, US.1).unwrap();
            for ((w, input), (owner, equipped)) in inputs(name, realm).into_iter().zip(&source) {
                assert_eq!(w, *owner);
                let mut slots = input.slots;
                let (offers, pinned) = bounds_for(name, realm, w).unwrap();
                let (n, limit) = bounds_with_equipment(name, realm, w, true).unwrap();
                assert_eq!(n, offers);
                assert_eq!(n, slots[0].len() + slots[1].len());
                let add = |slots: &[Vec<Offer<6>>; 2]| {
                    let mut found = HashSet::new();
                    for head in &slots[0] {
                        for chest in &slots[1] {
                            if head.price + chest.price <= MAX_COPPER {
                                let key: [u64; 6] = std::array::from_fn(|i| {
                                    u64::from(head.stats[i]) + u64::from(chest.stats[i])
                                });
                                found.insert(key);
                            }
                        }
                    }
                    found.len()
                };
                let pair_count = add(&slots);
                assert!(pair_count <= pinned);
                for (i, id) in [1859362742, 1860918173].into_iter().enumerate() {
                    let item = equipped.slots[i].iter().find(|o| o.lot == id).unwrap();
                    slots[i].push(Offer {
                        lot: 0,
                        price: 0,
                        stats: item.stats,
                    });
                }
                let actual = add(&slots);
                assert!(actual <= limit);
                println!("equipment,{name},{realm},{w:?},{offers},{pinned},{pair_count},{actual},{limit}");
                seen += 1;
            }
        }
        assert_eq!(seen, 42);
    }

    #[test]
    fn concurrent_admission_respects_the_reserved_peak() {
        for limit in [128 * MIB, 256 * MIB] {
            let plan = Plan::new(&[EU; 4], 4, false, 8, limit).unwrap();
            let started = AtomicUsize::new(0);
            let mut counts = vec![];
            requests::bounded(
                plan.memory(),
                8,
                4,
                |_, _| {
                    started.fetch_add(1, SeqCst);
                    Ok::<_, ()>(())
                },
                |_, _| counts.push(started.load(SeqCst)),
            )
            .unwrap();
            let cpus = std::thread::available_parallelism().map_or(1, |n| n.get());
            let width = if limit == 128 * MIB { 1 } else { cpus.min(4) };
            assert_eq!(counts[0], width);
            assert_eq!(counts.len(), 4);
            println!(
                "limit_MiB={} shared_bytes={} private_bytes={} first_wave={width}",
                limit / MIB,
                plan.memory().shared_bytes,
                plan.memory().request_bytes[0]
            );
        }
    }

    #[test]
    fn raw_caps_cover_all_realms_and_maximum_allowed_prices() {
        use crate::{catalog::Catalog, dbc, levels, prepared::Prepared};
        use retail_formulas::fury::profile::Control;
        use std::{fs, io::Read};
        let root = Path::new("../../apps/web/tests/auction/completion/fixtures");
        let actors = [
            Control::Elkardia
                .load_static(include_str!("../../fury-poc/hero.simc"))
                .unwrap(),
            Control::Mid1
                .load_static(include_str!("../../fury-poc/inputs/MID1.simc"))
                .unwrap(),
            Control::Mid2
                .load_static(include_str!("../../fury-poc/inputs/MID2.simc"))
                .unwrap(),
        ];
        let db = dbc::load(Path::new("data")).unwrap();
        let checks = levels::load(Path::new("data")).unwrap();
        let captures: std::collections::BTreeMap<String, serde_json::Value> =
            serde_json::from_str(include_str!("../captures.json")).unwrap();
        let mut checked = HashSet::new();
        for name in captures.keys() {
            let catalog = Catalog::load(root, name).unwrap();
            let manifest: serde_json::Value =
                serde_json::from_slice(&fs::read(root.join(name).join("manifest.json")).unwrap())
                    .unwrap();
            for entry in manifest["files"].as_array().unwrap() {
                let Some(id) = entry["id"].as_u64() else {
                    continue;
                };
                let realm = u32::try_from(id).unwrap();
                assert!(checked.insert((name, realm)));
                let (rows, raw, _, _) = shape(name, realm, Wearer::BloodElf81).unwrap();
                let mut bytes = Vec::new();
                flate2::read::MultiGzDecoder::new(
                    fs::File::open(root.join(name).join(format!("{realm}.json.gz"))).unwrap(),
                )
                .read_to_end(&mut bytes)
                .unwrap();
                assert_eq!(raw, bytes.len());
                drop(bytes);
                let markets =
                    Prepared::load_many(&catalog, realm, MAX_COPPER, &db, &checks, &Wearer::ALL)
                        .unwrap();
                let plan = Plan::for_party(
                    &[(name.as_str(), realm, MAX_COPPER); 3],
                    &Wearer::ALL,
                    true,
                    8,
                    256 * MIB,
                )
                .unwrap();
                assert_eq!(markets.len(), 3);
                let mut retained = 0;
                for (market, actor) in markets.iter().zip(&actors) {
                    let w = market.wearer();
                    let (offers, sums) = bounds_for(name, realm, w).unwrap();
                    assert_eq!(rows, market.receipt().rows);
                    let audit = market.audit();
                    assert_eq!(offers, audit.reasons["head"] + audit.reasons["chest"]);
                    assert_eq!(sums, market.exhaustive_stat_only(actor, 1).unwrap().unique);
                    retained += market.retained_bytes();
                }
                assert!(retained <= plan.prepared_bytes());
                println!(
                    "bound,{name},{realm},{rows},{raw},{retained},{},{},{},{},{}",
                    plan.prepared_bytes(),
                    plan.memory().shared_bytes,
                    plan.memory().request_bytes[0],
                    plan.memory().request_bytes[1],
                    plan.memory().request_bytes[2]
                );
            }
        }
        assert_eq!(checked.len(), SHAPES.len());
    }

    #[test]
    fn raw_caps_cover_every_supported_identity_and_unrelated_gear() {
        use crate::{catalog::Catalog, dbc, intake, levels};
        use sha2::{Digest, Sha256};
        let root = Path::new("../../apps/web/tests/auction/completion/fixtures");
        let db = dbc::load(Path::new("data")).unwrap();
        let levels = levels::load(Path::new("data")).unwrap();
        let party = Wearer::SUPPORTED;
        let mut total = 0;
        for &(name, realm, rows, _, limits) in SHAPES {
            let mut observed = [(0usize, 0usize); 2];
            // Capture the same per-lot decisions as the three independent
            // intake controls. Keep a streaming digest per wearer only.
            let mut digests: [Sha256; Wearer::SUPPORTED.len()] =
                std::array::from_fn(|_| Sha256::new());
            let mut visited = [0usize; Wearer::SUPPORTED.len()];
            let inputs = intake::collect_many(
                &Catalog::load(root, name).unwrap(),
                realm,
                MAX_COPPER,
                &db,
                &levels,
                &party,
                |w, a, mask, why, plain| {
                    visited[w.index()] += 1;
                    serde_json::to_writer(&mut digests[w.index()], &(a.id, mask, why, plain))
                        .unwrap();
                },
            )
            .unwrap();
            assert_eq!(inputs.len(), party.len());
            assert_eq!(visited, [rows; Wearer::SUPPORTED.len()]);
            let hashes = digests.map(|digest| digest.finalize());
            for level in [81, 90] {
                for (race, peer) in [
                    ("dark_iron_dwarf", "human"),
                    ("maghar_orc", "orc"),
                    ("nightborne", "orc"),
                    ("haranir_horde", "orc"),
                    ("haranir_alliance", "human"),
                ] {
                    let i = Wearer::for_identity(race, level).unwrap().index();
                    let j = Wearer::for_identity(peer, level).unwrap().index();
                    assert_eq!(hashes[i], hashes[j], "{name} {realm} {race} {level}");
                }
            }
            for ((w, input), expected) in inputs.into_iter().zip(party) {
                assert_eq!(w, expected);
                println!(
                    "decisions,{name},{realm},{w:?},{rows},{:x}",
                    hashes[w.index()]
                );
                assert_eq!(input.receipt.rows, rows);
                assert_eq!(input.audit.reasons.values().sum::<usize>(), rows);
                let [head, chest] = input.slots;
                let lots = head.len() + chest.len();
                assert_eq!(lots, input.audit.ordinary[0] + input.audit.ordinary[3]);
                let mut sums = HashSet::new();
                for a in &head {
                    for b in &chest {
                        assert_ne!(a.lot, b.lot);
                        if a.price + b.price <= MAX_COPPER {
                            let key: [u64; 6] = std::array::from_fn(|i| {
                                u64::from(a.stats[i]) + u64::from(b.stats[i])
                            });
                            sums.insert(key);
                        }
                    }
                }
                let pairs = sums.len();
                let max = &mut observed[usize::from(w.level() == 90)];
                max.0 = max.0.max(lots);
                max.1 = max.1.max(pairs);
                let (offers, limit) = bounds_with_equipment(name, realm, w, true).unwrap();
                println!(
                    "support,{name},{realm},{w:?},{},{rows},{},{},{pairs},{offers},{limit}",
                    w.level(),
                    head.len(),
                    chest.len()
                );
                assert!(lots <= offers);
                // Any independent equipment can add at most one new vector
                // per single purchase, and one for declining all purchases.
                assert!(pairs + lots + 1 <= limit);
                total += 1;
            }
            assert_eq!(observed, limits[3..], "{name}/{realm}");
        }
        assert_eq!(total, SHAPES.len() * party.len());
    }

    #[test]
    fn supplies_for_independent_profiles_include_every_single_and_no_purchase() {
        for w in Wearer::SUPPORTED {
            let at_81 = w.level() == 81;
            let (offers, pairs) = if at_81 { (274, 4154) } else { (343, 5565) };
            assert!(bounds_for(EU.0, US.1, w).is_err());
            if !Wearer::ALL.contains(&w) {
                assert_eq!(bounds_for(EU.0, EU.1, w), Ok((offers, pairs + offers + 1)));
                let us = bounds_for("us-20261225", 127, w).unwrap();
                assert_eq!(us, if at_81 { (77, 613) } else { (88, 793) });
                for changed in [false, true] {
                    let p =
                        Plan::for_equipment(&[EU], &[w], &[changed], true, 3, 128 * MIB).unwrap();
                    assert_eq!(
                        p.memory().request_bytes[0],
                        42 * MIB + (pairs + offers + 1) * 4096
                    );
                    assert_eq!(p.prepared_bytes(), 8192 + size_of::<Offer<6>>() * offers);
                }
            }
            // Unknown captures reserve fallback scratch only, then fail
            // catalog validation even if the request can afford the reserve.
            let p = Plan::for_party(&[("unknown", EU.1, 0)], &[w], true, 3, 128 * MIB).unwrap();
            assert!(p.check_source("unknown", EU.1).is_err());
            let mut rows = if at_81 { 4608 } else { 6144 };
            if !Wearer::ALL.contains(&w) {
                rows += 513;
            }
            assert_eq!(p.memory().request_bytes[0], 42 * MIB + rows * 4096);
        }
    }

    #[test]
    fn generated_profile_lists_reserve_unique_races_and_share_level_caches() {
        let party = Wearer::SUPPORTED;
        let mut state = 0x7a51dca8u32;
        let mut draw = || {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            (state >> 8) as usize
        };
        for round in 0..512 {
            let n = 1 + draw() % 35;
            let identities = if round == 0 {
                party.to_vec()
            } else {
                (0..n)
                    .map(|_| party[draw() % party.len()])
                    .collect::<Vec<_>>()
            };
            let full = round % 2 == 0;
            let workers = 1 + draw() % 8;
            let flags = identities
                .iter()
                .map(|_| draw() % 2 == 0)
                .collect::<Vec<_>>();
            let mut jobs = Vec::new();
            let mut private = Vec::new();
            let mut views = HashSet::new();
            let mut captures = HashSet::new();
            let mut prepared = 0;
            let levels = identities
                .iter()
                .map(|w| w.level())
                .collect::<HashSet<_>>()
                .len();
            for _ in 0..(1 + draw() % 8) {
                let (name, realm, rows, raw, sizes) = SHAPES[draw() % SHAPES.len()];
                let budget = MAX_COPPER - (draw() % 2) as u64;
                captures.insert(name);
                let scratch =
                    (2 * MIB + raw.next_power_of_two() + 384 * levels * rows.next_power_of_two())
                        .max(32 * MIB);
                for (i, &w) in identities.iter().enumerate() {
                    let index = Wearer::ALL.iter().position(|&x| x == w);
                    let size = sizes[index.unwrap_or(if w.level() == 81 { 3 } else { 4 })];
                    if views.insert((name, realm, budget, w)) {
                        prepared += 8192 + size_of::<Offer<6>>() * size.0;
                    }
                    let singles = if index.is_some() && !flags[i] {
                        0
                    } else {
                        size.0 + 1
                    };
                    let limit = size.1 + singles;
                    assert_eq!(
                        bounds_with_equipment(name, realm, w, flags[i]),
                        Ok((size.0, limit))
                    );
                    jobs.push((name, realm, budget));
                    private.push(scratch + if full { 4096 * limit } else { 0 });
                }
            }
            let shared = (48 + 2 * workers + 2 * captures.len()) * MIB
                + 262144 * identities.len()
                + 16384 * jobs.len()
                + prepared;
            let exact = shared + private.iter().max().unwrap();
            let build =
                |limit| Plan::for_equipment(&jobs, &identities, &flags, full, workers, limit);
            let plan = build(exact).unwrap();
            assert_eq!(plan.prepared_bytes(), prepared);
            assert_eq!(plan.memory().shared_bytes, shared);
            assert_eq!(plan.memory().request_bytes, private);
            assert!(build(exact - 1).is_err());
        }
    }
}
