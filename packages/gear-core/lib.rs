//! Numeric selection kernel. No filesystem, RNG, network or combat calls.
mod allocation;
#[cfg(not(target_arch = "wasm32"))]
mod auction;
#[cfg(not(target_arch = "wasm32"))]
mod calibration;
mod caps;
mod catalog;
mod cursor;
#[cfg(not(target_arch = "wasm32"))]
mod curves;
mod discovery;
mod enhancements;
#[cfg(not(target_arch = "wasm32"))]
mod exchange;
#[cfg(not(target_arch = "wasm32"))]
mod fights;
#[cfg(not(target_arch = "wasm32"))]
mod forever;
mod groups;
mod jewelry;
mod midnight;
mod mid2_sets;
mod mirrors;
mod modifiers;
mod prices;
mod results;
mod retail;
mod retail_equip;
mod substitutions;
mod warmup;
mod weights;
type Result<T> = std::result::Result<T, ()>;
const MAX_CELLS: usize = 16_777_216;
fn integer(x: f64) -> Result<u64> {
    let n = x as u64;
    if n < (1 << 53) && n as f64 == x {
        Ok(n)
    } else {
        Err(())
    }
}
fn index(x: f64) -> Result<usize> {
    integer(x)?.try_into().map_err(|_| ())
}

fn advance(cursor: &mut [usize], widths: &[usize], axis: usize) -> bool {
    cursor[axis + 1..].fill(0);
    for j in (0..=axis).rev() {
        cursor[j] += 1;
        if cursor[j] < widths[j] {
            return true;
        }
        cursor[j] = 0;
    }
    false
}
fn execute(op: u32, data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    match op {
        1 => retail::rank(data, out),
        2 => retail::walk(data, args, out, false),
        8 => prices::quote(data, args, out),
        9 => prices::bill(data, out),
        10..=12 => allocation::run(op, data, args, out),
        13 => allocation::independent(data, args, out),
        14 => weights::estimate(data, args, out),
        15 => weights::order(data, args, out),
        16 => weights::pareto(data, out),
        17 => results::compare(data, out),
        18 => results::observe(data, args, out),
        19 => results::screen(data, args, out),
        20 => retail_equip::admit(args, out),
        21 => retail_equip::inventory(args, out),
        22 => retail_equip::loadout(data, args, out),
        23 => retail_equip::restrictions(data, args, out),
        24 => retail_equip::prepared(data, args, out),
        25..=26 => warmup::run(op, data, args, out),
        27 => cursor::run(data, args, out),
        28 => prices::minima(data, args, out),
        29 => retail::walk(data, args, out, true),
        30 => modifiers::run(data, args, out),
        31 => prices::tiers(data, out),
        32 => enhancements::prepare(data, args, out),
        33 => results::rank_receipts(data, out),
        34 => enhancements::seeds(data, args, out),
        35 => enhancements::eligible(data, args, out),
        36 => enhancements::axis(data, args, out),
        37 => catalog::item(data, args, out),
        38 => catalog::character(data, args, out),
        39 => catalog::direct(data, out),
        40 => enhancements::deltas(data, args, out),
        41 => enhancements::order(data, args, out),
        42 => enhancements::shortlist(data, args, out),
        43 => groups::group(data, args, out),
        44 => groups::receipt_order(data, out),
        45 => groups::independent(data, args, out),
        46 => groups::dominated(data, args, out),
        47 => mirrors::pairs(data, args, out),
        48 => mirrors::skip(args, out),
        49 => caps::collisions(data, out),
        50 => caps::family(data, out),
        51 => caps::hands(data, args, out),
        52 => caps::hand_dominated(data, args, out),
        53 => prices::offers(data, args, out),
        54 => retail_equip::prepared(data, args, out).map(|_| 1),
        55 => substitutions::marginal(data, args, out),
        56 => substitutions::conditional(data, args, out),
        57 => substitutions::pairs::<false>(data, args, out),
        61 => substitutions::pairs::<true>(data, args, out),
        62 => midnight::offers(data, args, out),
        63 => midnight::source(data, args, out),
        64 => midnight::cut(data, args, out),
        65 => midnight::orders(data, args, out),
        66 => midnight::prepare(data, out),
        67 => results::leaders(data, args, out),
        68 => results::precision(data, args, out),
        69 => results::market(data, args, out),
        70 => discovery::market(data, args, out),
        71 => discovery::priority(data, args, out),
        72 => jewelry::matrix(data, args, out),
        73 => jewelry::totals(data, out),
        74 => jewelry::scrolls(data, out),
        75 => jewelry::powers(data, args, out),
        76 => results::publish(data, args, out),
        77 => results::scenarios(data, args, out),
        78 => results::stream_report(data, args, out),
        79 => results::rechecks(data, args, out),
        80 => results::singles(data, args, out),
        81 => retail_equip::armor_seeds(data, args, out),
        82 => prices::renewed(data, args, out),
        83 => prices::requested(data, args, out),
        84 => results::proposals(data, out),
        85 => enhancements::guarded(data, args, out),
        86 => jewelry::exchange_index(data, args, out),
        87 => jewelry::exchanges(data, args, out),
        88 => retail::seed_index(data, args, out),
        89 => retail::filtered(data, args, out),
        90 => results::display(data, out),
        91 => retail_equip::tier_seeds(data, args, out),
        58 => jewelry::hosts(data, args, out),
        59 => jewelry::combine(data, args, out),
        60 => jewelry::cheaper(data, args, out),
        #[cfg(not(target_arch = "wasm32"))]
        3..=4 => forever::run(op, data, args, out),
        #[cfg(not(target_arch = "wasm32"))]
        5 => forever::quotes(data, args, out),
        #[cfg(not(target_arch = "wasm32"))]
        7 => fights::run(data, args, out),
        _ => Err(()),
    }
}
#[no_mangle]
pub extern "C" fn gear_version() -> u32 {
    if cfg!(target_arch = "wasm32") {
        2
    } else {
        3
    }
}
#[cfg(target_arch = "wasm32")]
#[no_mangle]
pub extern "C" fn gear_alloc(n: usize) -> *mut f64 {
    if n == 0 || n > MAX_CELLS {
        return std::ptr::null_mut();
    }
    Box::into_raw(vec![0.; n].into_boxed_slice()) as *mut f64
}
/// # Safety
/// Release exactly one allocation returned by gear_alloc with its original length.
#[cfg(target_arch = "wasm32")]
#[no_mangle]
pub unsafe extern "C" fn gear_free(p: *mut f64, n: usize) {
    drop(unsafe { Box::from_raw(std::ptr::slice_from_raw_parts_mut(p, n)) });
}
/// # Safety
/// The two input arrays must remain valid during this synchronous call. The output
/// must be writable and disjoint. All lengths are counts of aligned doubles.
#[no_mangle]
pub unsafe extern "C" fn gear_run(
    op: u32,
    data: *const f64,
    n: usize,
    args: *const f64,
    m: usize,
    out: *mut f64,
    k: usize,
) -> isize {
    if data.is_null() || args.is_null() || out.is_null() || n.max(m).max(k) > MAX_CELLS {
        return -1;
    }
    let run = || unsafe {
        execute(
            op,
            std::slice::from_raw_parts(data, n),
            std::slice::from_raw_parts(args, m),
            std::slice::from_raw_parts_mut(out, k),
        )
    };
    match std::panic::catch_unwind(run) {
        Ok(Ok(size)) if size <= k => size as isize,
        _ => -1,
    }
}
