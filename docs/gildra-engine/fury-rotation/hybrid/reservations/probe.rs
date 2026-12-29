//! Release-only measurement harness. Count requested payloads, charging
//! both the new and old buffers when a reallocation may move the payload.
use retail_formulas::fury::{
    profile::Control,
    rotation::hybrid::{Comparison, SlayerTiming},
};
use retail_market::{catalog::Catalog, dbc, intake::MAX_COPPER, levels, prepared::Prepared};
use std::{
    alloc::{GlobalAlloc, Layout, System},
    fs,
    hint::black_box,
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
    let args: Vec<_> = std::env::args().skip(1).collect();
    let workers: usize = args[0].parse().unwrap();
    let groups: usize = args[1].parse().unwrap();
    let data = Path::new("data");
    let fixtures = Path::new("../../apps/web/tests/auction/completion/fixtures");
    let start = begin();
    let db = dbc::load(data).unwrap();
    let checks = levels::load(data).unwrap();
    let (tables_peak, tables_live) = end(start);
    let start = begin();
    let actor = Control::Elkardia
        .load_static(&fs::read_to_string(&args[2]).unwrap())
        .unwrap();
    let (actor_peak, actor_live) = end(start);
    let config = Comparison {
        branch: actor.branch(),
        timing: SlayerTiming::M70,
        duration_us: 120_000_000,
        seed: 56113,
        groups,
        workers,
        batch_size: 32,
    };
    println!("snapshot,realm,workers,groups,tables_peak,tables_live,actor_peak,actor_live,catalog_peak,catalog_live,prepare_peak,prepare_live,payload,offers,distinct,screen_peak,plate_solver_peak,control_screen_peak,control_batch_peak");
    for job in &args[3..] {
        let (capture, realm) = job.split_once('/').unwrap();
        let realm = realm.parse::<u32>().unwrap();
        let start = begin();
        let catalog = Catalog::load(fixtures, capture).unwrap();
        let (catalog_peak, catalog_live) = end(start);
        let start = begin();
        let prepared = Prepared::load(&catalog, realm, MAX_COPPER, &db, &checks).unwrap();
        let (prepare_peak, prepare_live) = end(start);
        let payload = prepared.retained_bytes();
        let reasons = prepared.audit().reasons;
        let offers = reasons["head"] + reasons["chest"];
        let start = begin();
        let market = prepared.streamed(&actor, workers).unwrap();
        let screen = market.screen().unwrap();
        let (screen_peak, _) = end(start);
        black_box(screen.predictions().count());
        let start = begin();
        let checked = screen.verify_paired(config, 2.).unwrap();
        let (plate_solver_peak, _) = end(start);
        black_box(checked.ranking());
        drop(checked);
        drop(market);
        let start = begin();
        let full = prepared.exhaustive(&actor, workers).unwrap();
        let distinct = full.unique;
        black_box(full.screen().unwrap().predictions().count());
        let candidates = full.candidates();
        let (control_screen_peak, _) = end(start);
        let start = begin();
        let ranks = config.rank(&candidates[..distinct.min(33)], 2.).unwrap();
        let (control_batch_peak, _) = end(start);
        black_box(ranks);
        println!("{capture},{realm},{workers},{groups},{tables_peak},{tables_live},{actor_peak},{actor_live},{catalog_peak},{catalog_live},{prepare_peak},{prepare_live},{payload},{offers},{distinct},{screen_peak},{plate_solver_peak},{control_screen_peak},{control_batch_peak}");
    }
}
