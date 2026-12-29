//! Reservation model for the five pinned captures and the level-81 plate
//! picker. These are allowances for live buffers, not an operating-system
//! RSS limit. See docs/gildra-engine/fury-rotation/hybrid/reservations.
use crate::intake::MAX_COPPER;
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

// (capture, realm, raw rows, decoded bytes, offers, distinct stat sums).
// The last two columns come from the Rust resolver at MAX_COPPER, including
// the equipped baseline in the sums. Tightening the price cap cannot add a
// new offer or sum. No prices, combat results or selection scores are used.
#[rustfmt::skip]
const SHAPES: &[(&str,u32,usize,usize,usize,usize)] = &[
    ("eu-20261224",      1925, 15140,  2721864,  36,  128),
    ("eu-20261224",      1403, 60178, 11152095, 275, 4589),
    ("eu-20261225-0022", 1925, 15112,  2710559,  36,  128),
    ("eu-20261225-0022", 1403, 60802, 11299741, 280, 4589),
    ("eu-20261225-0622", 1925, 14446,  2560230,  38,  158),
    ("eu-20261225-0622", 1403, 57644, 10636584, 272, 4301),
    ("us-20261225",       127, 24215,  4416160,  77,  589),
    ("us-20261225",      3693, 19309,  3668500,  17,   61),
    ("us-20261225",      1151, 10265,  1826310,  12,   19),
    ("us-20261225-0018",  127, 22894,  4145619,  74,  543),
    ("us-20261225-0018", 3693, 18971,  3617399,  16,   52),
    ("us-20261225-0018", 1151, 10258,  1808138,  12,   19),
    ("us-20261225-0018",   11, 41593,  7437647,  73,  429),
    ("us-20261225-0018", 3676, 57195, 10401877, 132,  758),
];

fn shape(capture: &str, realm: u32) -> Option<(usize, usize, usize, usize)> {
    SHAPES
        .iter()
        .find(|r| (r.0, r.1) == (capture, realm))
        .map(|r| (r.2, r.3, r.4, r.5))
}

/// Maximum offer count excluding equipped items and distinct affordable
/// stat sums including the equipped baseline.
pub fn bounds(capture: &str, realm: u32) -> Result<(usize, usize), String> {
    shape(capture, realm)
        .map(|(_, _, offers, sums)| (offers, sums))
        .ok_or_else(|| format!("no reserved dimensions for {capture}/{realm}"))
}

#[derive(Debug)]
pub struct Plan {
    limit_bytes: usize,
    shared_bytes: usize,
    request_bytes: Vec<usize>,
    captures: usize,
    markets: usize,
    prepared_bytes: usize,
}

impl Plan {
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
        if workers == 0 || workers > MAX_WORKERS {
            return Err("reservation requires 1..=8 workers".into());
        }
        if jobs.is_empty() || profiles == 0 {
            return Err("empty market batch or profile list".into());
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
        let mut captures = BTreeSet::new();
        let mut markets = BTreeSet::new();
        let mut prepared_bytes = 0usize;
        let mut request_bytes = Vec::with_capacity(jobs.len());
        for &(name, realm, copper) in jobs {
            if copper > MAX_COPPER {
                return Err("price exceeds variant coverage".into());
            }
            // Unknown inputs fail at the normal catalog or manifest boundary.
            // Reserve the largest supported dimensions until that check, so
            // an input error cannot skip an earlier request in a funded queue.
            let (rows, raw, offers, sums) =
                shape(name, realm).unwrap_or((65536, 16 * MIB, 512, 4608));
            if captures.insert(name) {
                shared_bytes = shared_bytes
                    .checked_add(CATALOG)
                    .ok_or("catalog size overflow")?;
            }
            if markets.insert((name, realm, copper)) {
                let bytes = RECEIPT + offers * size_of::<Offer<6>>();
                prepared_bytes = prepared_bytes
                    .checked_add(bytes)
                    .ok_or("prepared size overflow")?;
            }
            // Transient catalog parsing, raw intake and solving run in
            // sequence. Cover old/new Vec capacities, bonuses and modifiers
            // during growth, with a scratch floor for catalogs and solving.
            let intake = 2 * MIB + raw.next_power_of_two() + rows.next_power_of_two() * 384;
            let extra = if exhaustive { sums * CONTROL_ROW } else { 0 };
            request_bytes.push(SCRATCH.max(intake) + extra);
        }
        let plan = Self {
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
                let (name, realm, rows, raw, offers, sums) = SHAPES[draw() % SHAPES.len()];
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
        let actor = Control::Elkardia
            .load_static(include_str!("../../fury-poc/hero.simc"))
            .unwrap();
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
                let (rows, raw, offers, sums) = shape(name, realm).unwrap();
                let mut bytes = Vec::new();
                flate2::read::MultiGzDecoder::new(
                    fs::File::open(root.join(name).join(format!("{realm}.json.gz"))).unwrap(),
                )
                .read_to_end(&mut bytes)
                .unwrap();
                assert_eq!(raw, bytes.len());
                drop(bytes);
                let market = Prepared::load(&catalog, realm, MAX_COPPER, &db, &checks).unwrap();
                assert_eq!(rows, market.receipt().rows);
                let audit = market.audit();
                assert_eq!(offers, audit.reasons["head"] + audit.reasons["chest"]);
                assert_eq!(sums, market.exhaustive(&actor, 1).unwrap().unique);
                let plan = Plan::new(&[(name, realm, MAX_COPPER)], 1, true, 8, 128 * MIB).unwrap();
                assert!(market.retained_bytes() <= plan.prepared_bytes());
                println!(
                    "{name} {realm} {rows} {raw} {offers} {sums} {} {}",
                    market.retained_bytes(),
                    plan.prepared_bytes()
                );
            }
        }
        assert_eq!(checked.len(), SHAPES.len());
    }
}
