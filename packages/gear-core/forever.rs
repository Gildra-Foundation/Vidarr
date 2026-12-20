//! Each Worn value has a dense ID in its Python tuple order. ID zero is empty.
//! Both search modes use the same physical supply, inventory and budget rules.
#[path = "equipment.rs"]
pub mod equipment;
use super::{advance, index, integer, Result};
use std::cmp::Ordering;
use std::collections::HashSet;

const SLOTS: usize = 17;
// Layout emitted by gear_core.Market, one row per (base, suffix, enchant).
const BASE: usize = 0;
const UNIQUE: usize = 1;
const GROUP: usize = 2;
const TWO_HAND: usize = 3;
const OWNED: usize = 4;
const VARIANT: usize = 5;
const STOCK: usize = 6;
const ONE: usize = 7;
const TWO: usize = 8;
const ENCHANT: usize = 9;
const PRODUCT: usize = 10;
const EFFECT_LEVEL: usize = 11;
const WEAPON_DPS: usize = 12;
const FIELDS: usize = 13;
const MAX_AXES: usize = 9;
type Gear = [usize; SLOTS];

struct Reader<'a>(&'a [f64]);
impl<'a> Reader<'a> {
    fn take(&mut self, n: usize) -> Result<&'a [f64]> {
        let (a, b) = self.0.split_at_checked(n).ok_or(())?;
        self.0 = b;
        Ok(a)
    }
    fn number(&mut self) -> Result<f64> {
        let x = self.take(1)?[0];
        if x.is_finite() {
            Ok(x)
        } else {
            Err(())
        }
    }
    fn id(&mut self) -> Result<usize> {
        index(self.number()?)
    }
    fn gear(&mut self) -> Result<Gear> {
        let mut g = [0; SLOTS];
        for x in &mut g {
            *x = self.id()?
        }
        Ok(g)
    }
}

/// Cheapest whole-lot costs for one or two copies per variant. Buying two
/// consumes one multi-item lot or two distinct lots. The first minimum is
/// updated *after* pricing the pair so a single auction cannot sell twice.
pub fn quotes(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let [budget] = args else { return Err(()) };
    let cap = integer(*budget)? + 1;
    let mut rd = Reader(data);
    let mut cells = 0;
    while !rd.0.is_empty() {
        let count = rd.number()?;
        let pair = out.get_mut(cells..cells + 2).ok_or(())?;
        cells += 2;
        if count == -1. {
            pair.fill(0.); // available from a selected loot source
            continue;
        }
        let mut one = u64::MAX;
        let mut two = u64::MAX;
        for _ in 0..index(count)? {
            let price = integer(rd.number()?)?.min(cap);
            let quantity = rd.id()?;
            if quantity == 0 {
                return Err(());
            }
            if quantity >= 2 {
                two = two.min(price)
            }
            if one != u64::MAX {
                two = two.min((one + price).min(cap))
            }
            one = one.min(price);
        }
        for (dest, cost) in pair.iter_mut().zip([one, two]) {
            *dest = if cost == u64::MAX { -1. } else { cost as f64 };
        }
    }
    Ok(cells)
}

#[test]
fn quote_one_stack_or_distinct_lots() {
    let mut out = [0.; 10];
    let input = [
        -1., 0., 1., 4., 1., 3., 12., 3., 5., 1., 6., 1., 1., 20., 2.,
    ];
    assert_eq!(quotes(&input, &[15.], &mut out), Ok(10));
    assert_eq!(out, [0., 0., -1., -1., 4., -1., 5., 11., 16., 16.]);
    assert!(quotes(&[1., 4.], &[15.], &mut out).is_err());
    assert!(quotes(&[1., 4., 0.], &[15.], &mut out).is_err());
}

type Supply = (u64, u64, u64, u64);
#[derive(Default)]
struct Payment {
    items: Vec<(usize, usize)>,
    spare: std::collections::HashMap<usize, usize>,
    lines: Vec<Supply>,
}

struct Market<'a> {
    shared: bool,
    offers: &'a [Vec<Supply>],
    budget: u64,
    rows: &'a [f64],
    prices: &'a [f64],
    original: Gear,
    domains: Vec<(usize, &'a [f64])>,
}
impl<'a> Market<'a> {
    fn read(data: &'a [f64]) -> Result<Self> {
        let mut rd = Reader(data);
        let budget = integer(rd.number()?)?;
        let count = rd.id()?;
        let products = rd.id()?;
        let original = rd.gear()?;
        let rows = rd.take(count.checked_mul(FIELDS).ok_or(())?)?;
        let prices = rd.take(products.checked_mul(SLOTS).ok_or(())?)?;
        let n = rd.id()?;
        if n == 0 || n > SLOTS || original.iter().any(|i| *i >= count) {
            return Err(());
        }
        let mut domains = Vec::new();
        for _ in 0..n {
            let slot = rd.id()?;
            let width = rd.id()?;
            if slot >= SLOTS || width == 0 {
                return Err(());
            }
            domains.push((slot, rd.take(width)?));
        }
        if !rd.0.is_empty() {
            return Err(());
        }
        Ok(Self {
            budget,
            shared: false,
            offers: &[],
            rows,
            prices,
            original,
            domains,
        })
    }
    fn row(&self, i: usize) -> &[f64] {
        &self.rows[i * FIELDS..][..FIELDS]
    }
    fn valid(&self, g: &Gear) -> bool {
        if g[15] != 0 && self.row(g[14])[TWO_HAND] != 0. {
            return false;
        }
        for (j, &i) in g.iter().enumerate() {
            if i == 0 {
                continue;
            }
            let r = self.row(i);
            if r[UNIQUE] == 0. && r[GROUP] == 0. {
                continue;
            }
            for &other in &g[..j] {
                let o = self.row(other);
                if (r[UNIQUE] != 0. && o[BASE] == r[BASE])
                    || (r[GROUP] != 0. && o[GROUP] == r[GROUP])
                {
                    return false;
                }
            }
        }
        true
    }
    // Reserve exact owned copies first. A spare enchanted copy can be overwritten
    // for an upgrade, but can never count as a free unenchanted item.
    fn price(&self, g: &Gear) -> Option<u64> {
        self.settle(g, None)
    }

    fn settle(&self, g: &Gear, mut receipt: Option<&mut Payment>) -> Option<u64> {
        let mut total = 0;
        let mut goods = [(0usize, 0usize); SLOTS];
        let mut classes = 0;
        // A bucket only narrows the possible matches. Compare full variant
        // IDs before consuming a slot, including on hash collisions.
        let mut buckets = [0u32; 64];
        let mut remaining = 0u32;
        let mut scrolls = [0usize; SLOTS];
        for (slot, &i) in g.iter().enumerate() {
            if i != 0 {
                buckets[self.row(i)[VARIANT] as usize % 64] |= 1 << slot;
                remaining |= 1 << slot;
            }
        }
        while remaining != 0 {
            let j = remaining.trailing_zeros() as usize;
            let x = self.row(g[j]);
            let variant = x[VARIANT] as usize;
            let mut candidates = remaining & buckets[variant % 64];
            let mut spare = x[STOCK] as usize;
            let (mut bare, mut upgrades) = (0, 0usize);
            while candidates != 0 {
                let k = candidates.trailing_zeros() as usize;
                candidates &= candidates - 1;
                let i = g[k];
                let row = self.row(i);
                if k != j && row[VARIANT] != x[VARIANT] {
                    continue;
                }
                remaining &= !(1 << k);
                // Fold identical copies once. Only copies still needed after
                // reserving exact owned gear require a new scroll.
                let mut count = 1;
                let mut rest = candidates;
                while rest != 0 {
                    let pos = rest.trailing_zeros() as usize;
                    rest &= rest - 1;
                    if g[pos] == i {
                        count += 1;
                        candidates &= !(1 << pos);
                        remaining &= !(1 << pos);
                    }
                }
                let owned = count.min(row[OWNED] as usize);
                spare = spare.checked_sub(owned)?;
                if row[ENCHANT] == 0. {
                    bare += count - owned;
                } else {
                    upgrades += count - owned;
                    scrolls[k] = count - owned;
                }
            }
            if let Some(bill) = receipt.as_deref_mut() {
                if spare > 0 {
                    bill.spare.insert(variant, spare);
                }
            }
            let need = bare + upgrades.saturating_sub(spare);
            if need > 0 {
                if need > 2 {
                    return None;
                }
                let price = x[if need == 1 { ONE } else { TWO }];
                if price < 0. {
                    return None;
                }
                total += price as u64;
                if total > self.budget {
                    return None;
                }
                if let Some(bill) = receipt.as_deref_mut() {
                    bill.items.push((variant, need));
                }
            }
        }
        // Group purchases by the first occurrence of each exact equipped
        // instance. Distinct scroll groups can draw on the same physical supply.
        for (j, count) in scrolls.into_iter().enumerate() {
            if count == 0 {
                continue;
            }
            let row = self.row(g[j]);
            let group = (row[PRODUCT] as usize).checked_sub(1)?;
            let pos = goods[..classes]
                .iter()
                .position(|&(v, _)| v == group)
                .unwrap_or_else(|| {
                    goods[classes] = (group, 0);
                    classes += 1;
                    classes - 1
                });
            goods[pos].1 += count;
        }
        if classes == 0 {
            return Some(total);
        }
        if !self.shared && receipt.is_none() {
            for &(group, count) in &goods[..classes] {
                for &unit in self.prices.get(group * SLOTS..group * SLOTS + count)? {
                    if unit < 0. {
                        return None;
                    }
                    total += unit as u64;
                }
            }
        } else {
            let mut used = std::collections::HashMap::new();
            for &(group, mut count) in &goods[..classes] {
                for &(price, id, qty, product) in self.offers.get(group)? {
                    let taken = used.entry(id).or_insert(0u64);
                    let n = (count as u64).min(qty.checked_sub(*taken)?);
                    if n == 0 {
                        continue;
                    }
                    let line = n.checked_mul(price)?;
                    total = total.checked_add(line)?;
                    if total > self.budget {
                        return None;
                    }
                    *taken += n;
                    if let Some(bill) = receipt.as_deref_mut() {
                        bill.lines.push((id, product, n, line));
                    }
                    count -= n as usize;
                    if count == 0 {
                        break;
                    }
                }
                if count > 0 {
                    return None;
                }
            }
        }
        (total <= self.budget).then_some(total)
    }
}

struct Curve<'a> {
    axis: usize,
    slope: f64,
    knots: &'a [f64],
}
struct Model<'a> {
    compensated: bool,
    limit: usize,
    axes: Vec<(f64, f64)>,
    coeff: &'a [f64],
    means: &'a [f64],
    origin: f64,
    curves: Vec<Curve<'a>>,
    hand: &'a [f64],
    stats: &'a [f64],
}
impl<'a> Model<'a> {
    fn read(args: &'a [f64], count: usize) -> Result<Self> {
        let mut r = Reader(args);
        let limit = r.id()?;
        let compensated = r.id()? != 0;
        let dims = r.id()?;
        let corners = r.id()?;
        let num = r.id()?;
        if dims > MAX_AXES || corners > 3 || corners > dims || num > dims || limit == 0 {
            return Err(());
        }
        let hand = r.take(3)?;
        let coeff = r.take(dims)?;
        let mut axes = Vec::new();
        for _ in 0..corners {
            let lo = r.number()?;
            let hi = r.number()?;
            if hi <= lo {
                return Err(());
            }
            axes.push((lo, hi))
        }
        let means = r.take(1 << corners)?;
        let origin = r.number()?;
        let mut curves = vec![];
        for _ in 0..num {
            let axis = r.id()?;
            let slope = r.number()?;
            let n = r.id()?;
            if axis >= dims || n < 2 || n > 128 {
                return Err(());
            }
            curves.push(Curve {
                axis,
                slope,
                knots: r.take(2 * n)?,
            });
        }
        let stats = r.take(count * (dims + 1))?;
        if !r.0.is_empty() {
            return Err(());
        }
        Ok(Self {
            limit,
            compensated,
            coeff,
            axes,
            means,
            origin,
            curves,
            hand,
            stats,
        })
    }
    fn vector(&self, id: usize) -> &[f64] {
        let n = self.coeff.len() + 1;
        &self.stats[id * n..][..n]
    }
    // CPython 3.12+ uses compensated float summation. Preserve the old left
    // fold when comparing against older workers and archives.
    fn sum(&self, terms: impl Iterator<Item = f64>) -> f64 {
        Self::total(self.compensated, terms)
    }
    fn total(compensated: bool, terms: impl Iterator<Item = f64>) -> f64 {
        let (mut hi, mut lo) = (0f64, 0f64);
        for x in terms {
            let t = hi + x;
            if compensated {
                lo += if hi.abs() >= x.abs() {
                    (hi - t) + x
                } else {
                    (x - t) + hi
                }
            }
            hi = t;
        }
        hi + lo
    }
    fn adjustment(&self, d: &[f64]) -> Option<f64> {
        if self.coeff.is_empty() {
            return Some(0.);
        }
        let joint = self.interpolate(d)?;
        Some(joint - self.origin - self.sum(self.coeff.iter().zip(d).map(|(a, b)| a * b)))
    }
    fn surface(axes: &[(f64, f64)], means: &[f64], d: &[f64]) -> Option<f64> {
        let mut values = [0.; 8];
        values[..means.len()].copy_from_slice(means);
        for (j, &(lo, hi)) in axes.iter().enumerate().rev() {
            if d[j] < lo || d[j] > hi {
                return None;
            }
            let f = (d[j] - lo) / (hi - lo);
            for k in 0..1 << j {
                let a = values[2 * k];
                values[k] = a + (values[2 * k + 1] - a) * f
            }
        }
        Some(values[0])
    }
    fn interpolate(&self, d: &[f64]) -> Option<f64> {
        let mut joint = Self::surface(&self.axes, self.means, d)?;
        for c in &self.curves {
            let x = d[c.axis];
            if x == 0. {
                continue;
            }
            let v = c
                .knots
                .windows(4)
                .step_by(2)
                .find(|a| x >= a[0] && x <= a[2])?;
            let gain = if x == v[0] {
                v[1]
            } else {
                v[1] + (v[3] - v[1]) * ((x - v[0]) / (v[2] - v[0]))
            };
            joint += gain - c.slope * x;
        }
        Some(joint)
    }
    fn estimate(&self, market: &Market, g: &Gear) -> f64 {
        let mut delta = [0.; MAX_AXES];
        let mut terms = [0.; SLOTS];
        for (slot, &i) in g.iter().enumerate() {
            let old = market.original[slot];
            if i == old {
                continue;
            }
            let before = self.vector(old);
            let after = self.vector(i);
            let score = |id: usize, v: &[f64]| {
                if slot >= 14 {
                    v[0] + self.hand[slot - 14] * market.row(id)[WEAPON_DPS]
                } else {
                    v[0]
                }
            };
            terms[slot] = score(i, after) - score(old, before);
            for j in 0..self.coeff.len() {
                delta[j] -= before[1 + j];
                delta[j] += after[1 + j]
            }
        }
        self.sum(terms.into_iter()) + self.adjustment(&delta).unwrap_or(0.)
    }
}

#[derive(Clone, Copy)]
struct Candidate<T> {
    key: T,
    gain: f64,
    price: u64,
}
fn desc(a: f64, b: f64) -> Ordering {
    b.partial_cmp(&a).unwrap()
}
fn rank<T: Ord>(a: &Candidate<T>, b: &Candidate<T>) -> Ordering {
    desc(a.gain, b.gain)
        .then(a.price.cmp(&b.price))
        .then_with(|| a.key.cmp(&b.key))
}
fn paid<T: Ord>(a: &Candidate<T>, b: &Candidate<T>) -> Ordering {
    desc(a.gain / a.price as f64, b.gain / b.price as f64).then_with(|| rank(a, b))
}
fn shortlist(m: &Market, model: &Model, slot: usize, ids: &[f64]) -> Result<Vec<usize>> {
    let old = m.original[slot];
    let mut all = Vec::with_capacity(ids.len());
    for &value in ids {
        let id = index(value)?;
        let mut g = [0; SLOTS];
        g[slot] = id;
        let price = m.price(&g).unwrap_or(m.budget + 1);
        let mut g = m.original;
        g[slot] = id;
        let gain = model.estimate(m, &g);
        all.push(Candidate {
            key: id,
            price,
            gain,
        });
    }
    all.sort_unstable_by(rank);
    let mut value: Vec<_> = all
        .iter()
        .filter(|x| x.gain > 0. && x.price > 0 && x.price <= m.budget)
        .copied()
        .collect();
    value.sort_unstable_by(paid);
    let mut top = vec![old];
    let mut add = |id| {
        if !top.contains(&id) {
            top.push(id)
        }
    };
    for c in all
        .iter()
        .take(5)
        .chain(value.iter().take(4))
        .chain(all.iter().filter(|x| x.price == 0 && x.key != old).take(4))
    {
        add(c.key)
    }
    for (field, limit) in [(EFFECT_LEVEL, 2), (WEAPON_DPS, 3)] {
        if field == WEAPON_DPS && slot < 14 {
            continue;
        }
        let mut special: Vec<_> = all
            .iter()
            .filter(|x| {
                if field == EFFECT_LEVEL {
                    m.row(x.key)[EFFECT_LEVEL] >= 0.
                } else {
                    x.key != 0
                }
            })
            .collect();
        special.sort_unstable_by(|a, b| {
            desc(m.row(a.key)[field], m.row(b.key)[field])
                .then(a.price.cmp(&b.price))
                .then(a.key.cmp(&b.key))
        });
        for c in special.iter().take(limit) {
            add(c.key)
        }
    }
    Ok(top)
}

fn quick(m: &Market, model: &Model, out: &mut [f64]) -> Result<usize> {
    let clear = m.domains.iter().any(|(s, d)| *s == 15 && d.contains(&0.));
    let mut singles = vec![];
    let mut beam = vec![];
    for &(slot, domain) in &m.domains {
        let choices = shortlist(m, model, slot, domain)?;
        let mut solo = vec![];
        let mut expanded = Vec::new();
        let mut seen = HashSet::new();
        for prior in std::iter::once(&m.original).chain(beam.iter().filter(|g| **g != m.original)) {
            for &x in &choices {
                let mut g = *prior;
                g[slot] = x;
                if slot == 14 && clear && m.row(x)[TWO_HAND] != 0. {
                    g[15] = 0
                }
                if !seen.insert(g) || !m.valid(&g) {
                    continue;
                }
                if let Some(price) = m.price(&g) {
                    expanded.push(Candidate {
                        key: g,
                        gain: model.estimate(m, &g),
                        price,
                    });
                    if *prior == m.original && x != m.original[slot] {
                        solo.push(g)
                    }
                }
            }
        }
        singles.push(solo);
        let mut by: Vec<_> = (0..expanded.len()).collect();
        by.sort_unstable_by(|&a, &b| rank(&expanded[a], &expanded[b]));
        let mut value: Vec<_> = by
            .iter()
            .copied()
            .filter(|&j| expanded[j].price > 0 && expanded[j].gain > 0.)
            .collect();
        value.sort_unstable_by(|&a, &b| paid(&expanded[a], &expanded[b]));
        let free: Vec<_> = by
            .iter()
            .copied()
            .filter(|&j| expanded[j].price == 0 && expanded[j].key != m.original)
            .take(4)
            .collect();
        beam.clear();
        let mut used = vec![false; expanded.len()];
        for j in 0..model.limit.min(by.len()) {
            for order in [&by, &value, &free] {
                if let Some(&k) = order.get(j) {
                    if !used[k] && beam.len() < model.limit {
                        used[k] = true;
                        beam.push(expanded[k].key)
                    }
                }
            }
        }
    }
    let mut one = vec![];
    for i in 0..singles.iter().map(Vec::len).max().unwrap_or(0) {
        for v in &singles {
            if let Some(g) = v.get(i) {
                one.push(*g)
            }
        }
    }
    let reserve = one.len().min((model.limit / 3).max(1));
    let mut seen = HashSet::new();
    let mut n = 0;
    for g in std::iter::once(&m.original)
        .chain(&one[..reserve])
        .chain(&beam)
        .chain(&one[reserve..])
    {
        if seen.insert(g) {
            for &id in g {
                *out.get_mut(n).ok_or(())? = id as f64;
                n += 1;
            }
            if seen.len() >= model.limit {
                break;
            }
        }
    }
    Ok(n)
}

pub fn run(op: u32, data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let m = Market::read(data)?;
    match op {
        3 => quick(&m, &Model::read(args, m.rows.len() / FIELDS)?, out),
        4 => full(&m, args, out),
        _ => Err(()),
    }
}

// Preserve durable window boundaries including invalid leaves. Return counts
// by prefix depth so the Python boundary can reconstruct arbitrary-size
// ordinals without rounding a product of radices to a double or u64.
fn full(m: &Market, args: &[f64], out: &mut [f64]) -> Result<usize> {
    traverse(m, args, out, None)
}

fn traverse(
    m: &Market,
    args: &[f64],
    out: &mut [f64],
    known: Option<&HashSet<Gear>>,
) -> Result<usize> {
    let mut rd = Reader(args);
    let limit = rd.id()?;
    let n = m.domains.len();
    if !(1..=256).contains(&limit) || out.len() < 1 + 2 * n + limit * SLOTS {
        return Err(());
    }
    let mut fixed = m.original;
    let mut widths = [1usize; SLOTS];
    let mut cursor = [0usize; SLOTS];
    let mut stride = [1usize; SLOTS];
    for (i, &(s, items)) in m.domains.iter().enumerate() {
        fixed[s] = 0;
        widths[i] = items.len();
        cursor[i] = rd.id()?;
        if cursor[i] >= widths[i] {
            return Err(());
        }
    }
    for i in (0..n - 1).rev() {
        stride[i] = (stride[i + 1] * widths[i + 1]).min(256)
    }
    let mut seen = HashSet::new();
    while !rd.0.is_empty() {
        seen.insert(rd.gear()?);
    }
    let seen = known.unwrap_or(&seen);
    let mut pos = 1 + 2 * n;
    out[..pos].fill(0.);
    let (mut consumed, mut leaves) = (0, 0);
    while consumed < 256 && leaves < limit {
        let mut gear = fixed;
        let mut axis = n - 1;
        let mut rejection = None;
        for (j, &(s, items)) in m.domains.iter().enumerate() {
            gear[s] = index(items[cursor[j]])?;
            if stride[j] > 1 && cursor[j + 1..n].iter().all(|&x| x == 0) {
                if !m.valid(&gear) {
                    rejection = Some(0)
                } else if !m.shared && m.price(&gear).is_none() {
                    // With overlapping supplies a later slot can change purchase order.
                    rejection = Some(1)
                }
                if rejection.is_some() {
                    axis = j;
                    break;
                }
            }
        }
        if let Some(reason) = rejection {
            out[1 + 2 * axis + reason] += 1.;
        } else if seen.contains(&gear) {
            out[0] += 1.;
        } else {
            leaves += 1;
            if !m.valid(&gear) {
                out[1 + 2 * axis] += 1.;
            } else if m.price(&gear).is_none() {
                out[2 + 2 * axis] += 1.;
            } else {
                for i in gear {
                    out[pos] = i as f64;
                    pos += 1;
                }
            }
        }
        consumed += stride[axis];
        if !advance(&mut cursor[..n], &widths[..n], axis) {
            break;
        }
    }
    Ok(pos)
}

#[cfg(test)]
#[path = "settlement_tests.rs"]
mod settlement_tests;
