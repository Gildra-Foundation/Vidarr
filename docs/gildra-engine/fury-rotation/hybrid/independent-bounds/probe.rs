//! Allocation meter from the reservations report with the same realloc policy.
use retail_market::{catalog::Catalog, dbc, intake::MAX_COPPER, levels, prepared::Prepared};
use std::{
    alloc::{GlobalAlloc, Layout, System},
    path::Path,
    sync::atomic::{AtomicUsize, Ordering::SeqCst},
};
static LIVE: AtomicUsize = AtomicUsize::new(0);
static PEAK: AtomicUsize = AtomicUsize::new(0);
struct Meter;
fn add(n: usize) {
    let bytes = LIVE.fetch_add(n, SeqCst) + n;
    PEAK.fetch_max(bytes, SeqCst);
}
// SAFETY: all allocations and deallocations are forwarded unchanged to
// System. The accounting uses only atomics, no recursion through allocation.
unsafe impl GlobalAlloc for Meter {
    unsafe fn alloc(&self, l: Layout) -> *mut u8 {
        let p = unsafe { System.alloc(l) };
        if !p.is_null() {
            add(l.size());
        }
        p
    }
    unsafe fn alloc_zeroed(&self, l: Layout) -> *mut u8 {
        let p = unsafe { System.alloc_zeroed(l) };
        if !p.is_null() {
            add(l.size());
        }
        p
    }
    unsafe fn dealloc(&self, p: *mut u8, l: Layout) {
        unsafe { System.dealloc(p, l) };
        LIVE.fetch_sub(l.size(), SeqCst);
    }
    unsafe fn realloc(&self, p: *mut u8, l: Layout, n: usize) -> *mut u8 {
        let q = unsafe { System.realloc(p, l, n) };
        if !q.is_null() {
            add(n);
            LIVE.fetch_sub(l.size(), SeqCst);
        }
        q
    }
}
#[global_allocator]
static METER: Meter = Meter;
fn begin() -> usize {
    let v = LIVE.load(SeqCst);
    PEAK.store(v, SeqCst);
    v
}
fn end(base: usize) -> (usize, usize) {
    (
        PEAK.load(SeqCst) - base,
        LIVE.load(SeqCst).saturating_sub(base),
    )
}

fn main() {
    use retail_market::catalog::Wearer;
    use retail_market::reservations::Plan;

    const MIB: usize = 1 << 20;
    let data = Path::new("data");
    let fixtures = Path::new("../../apps/web/tests/auction/completion/fixtures");
    let start = begin();
    let db = dbc::load(data).unwrap();
    let checks = levels::load(data).unwrap();
    let (tables_peak, tables_live) = end(start);
    let args: Vec<_> = std::env::args().skip(1).collect();
    let mut jobs = Vec::new();
    for job in &args {
        let (capture, realm) = job.split_once('/').unwrap();
        jobs.extend(std::iter::repeat_n(
            (capture, realm.parse::<u32>().unwrap(), MAX_COPPER),
            16,
        ));
    }
    let wearers = Wearer::SUPPORTED;
    let build = |full, limit| Plan::for_equipment(&jobs, &wearers, &[true; 16], full, 8, limit);
    let planning = std::time::Instant::now();
    for _ in 0..1024 {
        std::hint::black_box(build(false, 256 * MIB).unwrap());
    }
    eprintln!("ns_per_plan={}", planning.elapsed().as_nanos() / 1024);
    let plan = build(false, 256 * MIB).unwrap();
    assert_eq!(jobs.len(), 224);
    assert_eq!(plan.markets(), 14);
    assert_eq!(plan.captures(), 5);
    for full in [false, true] {
        let p = build(full, 256 * MIB).unwrap();
        let private = *p.memory().request_bytes.iter().max().unwrap();
        let total = p.memory().shared_bytes + private;
        assert!(build(full, total).is_ok());
        assert!(build(full, total - 1).is_err());
        eprintln!(
            "full={full} shared={} prepared={} largest={} exact={total}",
            p.memory().shared_bytes,
            p.prepared_bytes(),
            private
        );
    }
    println!("capture,realm,tables_peak,tables_live,catalog_peak,catalog_live,prepare_peak,prepare_live,payload,reserved,scratch");
    let mut catalogs = std::collections::BTreeMap::new();
    let mut retained = Vec::new();
    let mut total_live = 0;
    for (i, chunk) in jobs.chunks_exact(16).enumerate() {
        let (capture, realm, budget) = chunk[0];
        let start = begin();
        let catalog = catalogs
            .entry(capture)
            .or_insert_with(|| Catalog::load(fixtures, capture).unwrap());
        let (catalog_peak, catalog_live) = end(start);
        assert!(catalog_peak <= 32 * MIB && catalog_live <= 2 * MIB);
        let start = begin();
        let views = Prepared::load_many(catalog, realm, budget, &db, &checks, &wearers).unwrap();
        let (peak, live) = end(start);
        let payload = views.iter().map(|m| m.retained_bytes()).sum::<usize>();
        let one = Plan::for_equipment(chunk, &wearers, &[true; 16], false, 8, 256 * MIB).unwrap();
        let reserved = one.prepared_bytes();
        let scratch = plan.memory().request_bytes[i * wearers.len()];
        assert!(payload <= reserved && live <= reserved && peak <= scratch);
        assert_eq!(views.len(), wearers.len());
        for (m, w) in views.iter().zip(wearers) {
            assert_eq!(m.wearer(), w);
            let audit = m.audit();
            assert_eq!(m.receipt().rows, audit.reasons.values().sum::<usize>());
        }
        total_live += live;
        println!("{capture},{realm},{tables_peak},{tables_live},{catalog_peak},{catalog_live},{peak},{live},{payload},{reserved},{scratch}");
        retained.push(views);
    }
    assert!(total_live <= plan.prepared_bytes());
    assert_eq!(retained.len(), 14);
}
