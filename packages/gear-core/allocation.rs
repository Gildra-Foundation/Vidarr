//! Allocate a fixed set of effects to physical auctions. A purchased stack can
//! cover any subset of its slots up to stock. Each DP layer consumes a lot once.
use super::{index, integer, Result};
use std::cell::RefCell;
use std::collections::{BTreeMap, HashMap, VecDeque};

struct Ids {
    text: Vec<u16>,
    offsets: Vec<usize>,
}
impl Ids {
    fn get(&self, index: usize) -> &[u16] {
        &self.text[self.offsets[index]..self.offsets[index + 1]]
    }
    fn push(&mut self, codes: &[f64]) -> usize {
        let i = self.offsets.len() - 1;
        self.text.extend(codes.iter().map(|&x| x as u16));
        self.offsets.push(self.text.len());
        i
    }
}
struct Lot {
    mask: u16,
    fields: [f64; 4], // price, quantity, item, variant
    choices: [usize; 16],
}
#[derive(Clone, Default)]
struct Purchase {
    cost: f64,
    options: Vec<usize>,
}
impl Purchase {
    // Match the JS UTF-16 comparison of sorted IDs joined by '|', including
    // cases where one ID is a prefix of another.
    fn key(&self, ids: &Ids) -> Vec<u16> {
        let mut keys: Vec<_> = self.options.iter().map(|&i| ids.get(i)).collect();
        keys.sort_unstable();
        keys.join(&124)
    }
}
#[derive(Default)]
struct Layer {
    entries: Vec<(u16, Purchase)>,
    positions: BTreeMap<u16, usize>,
}
impl Layer {
    fn start() -> Self {
        Self {
            entries: vec![(0, Purchase::default())],
            positions: BTreeMap::from([(0, 0)]),
        }
    }
    fn update(&mut self, mask: u16, candidate: Purchase, ids: &Ids) {
        if let Some(&j) = self.positions.get(&mask) {
            let old = &mut self.entries[j].1;
            if candidate.cost < old.cost
                || (candidate.cost == old.cost && candidate.key(ids) < old.key(ids))
            {
                *old = candidate;
            }
        } else {
            self.positions.insert(mask, self.entries.len());
            self.entries.push((mask, candidate));
        }
    }
}
struct Component {
    mask: u16,
    lots: VecDeque<usize>,
    single: Option<(f64, usize)>,
}
struct Search {
    ids: Ids,
    lots: Vec<Lot>,
    components: VecDeque<Component>,
    budget: f64,
    result: Purchase,
    layer: Layer,
    previous: Vec<(u16, Purchase)>,
    state: usize,
    subset: u16,
}
enum Step {
    Done(Purchase),
    Yield,
    Impossible,
    Error(f64),
}
fn safe(x: f64) -> bool {
    integer(x.abs()).is_ok()
}
impl Search {
    fn new(mut rows: &[f64], args: &[f64]) -> Result<Option<Self>> {
        let &[n, budget, count] = args else {
            return Err(());
        };
        let n = index(n)?;
        if n > 16 {
            return Err(());
        }
        let count = index(count)?;
        if count > rows.len() / 7 {
            return Err(());
        }
        let mut ids = Ids {
            text: Vec::with_capacity(rows.len() - 7 * count),
            offsets: Vec::with_capacity(count + 1),
        };
        ids.offsets.push(0);
        let mut lots = Vec::<Lot>::with_capacity(count);
        let mut seen = HashMap::with_capacity(count);
        let mut components: Vec<_> = (0..n).map(|i| 1u16 << i).collect();
        while !rows.is_empty() {
            let row = rows.get(..7).ok_or(())?;
            let slot = index(row[0])?;
            if slot >= n {
                return Err(());
            }
            let lot_id = integer(row[1])?;
            let size = index(row[6])?;
            rows = &rows[7..];
            let id = ids.push(rows.get(..size).ok_or(())?);
            rows = &rows[size..];
            let fields = row[2..6].try_into().map_err(|_| ())?;
            let pos = *seen.entry(lot_id).or_insert_with(|| {
                lots.push(Lot {
                    mask: 0,
                    fields,
                    choices: [usize::MAX; 16],
                });
                lots.len() - 1
            });
            let lot = &mut lots[pos];
            if lot.fields != fields {
                return Ok(None);
            }
            let old = lot.choices[slot];
            if old == usize::MAX || ids.get(id) < ids.get(old) {
                lot.choices[slot] = id
            }
            if lot.mask != 0 {
                let union = components[slot] | components[lot.mask.trailing_zeros() as usize];
                if union != components[slot] {
                    for mask in &mut components {
                        if *mask & union != 0 {
                            *mask = union
                        }
                    }
                }
            }
            lot.mask |= 1 << slot;
        }
        let mut groups = VecDeque::new();
        for (i, &mask) in components.iter().enumerate() {
            if mask.trailing_zeros() as usize == i {
                groups.push_back(Component {
                    mask,
                    lots: VecDeque::new(),
                    single: None,
                });
            }
        }
        for (i, lot) in lots.iter().enumerate() {
            let part = groups
                .iter_mut()
                .find(|c| c.mask & lot.mask != 0)
                .ok_or(())?;
            part.lots.push_back(i);
        }
        Ok(Some(Self {
            ids,
            lots,
            components: groups,
            budget,
            result: Purchase::default(),
            layer: Layer::start(),
            previous: Vec::new(),
            state: 0,
            subset: 0,
        }))
    }
    fn step(&mut self) -> Step {
        let mut left = 256;
        while let Some(c) = self.components.front_mut() {
            if c.mask.is_power_of_two() {
                let slot = c.mask.trailing_zeros() as usize;
                while let Some(i) = c.lots.pop_front() {
                    let lot = &self.lots[i];
                    let price = lot.fields[0];
                    if lot.fields[1] >= 1. {
                        if !safe(price) {
                            return Step::Error(-3.);
                        }
                        let option = lot.choices[slot];
                        if price <= self.budget - self.result.cost
                            && c.single.is_none_or(|(cost, id)| {
                                price < cost
                                    || (price == cost && self.ids.get(option) < self.ids.get(id))
                            })
                        {
                            c.single = Some((price, option));
                        }
                    }
                    left -= 1;
                    if left == 0 {
                        return Step::Yield;
                    }
                }
                let Some((cost, id)) = c.single else {
                    return Step::Impossible;
                };
                self.result.cost += cost;
                self.result.options.push(id);
                self.components.pop_front();
                continue;
            }
            while let Some(&i) = c.lots.front() {
                let lot = &self.lots[i];
                if self.previous.is_empty() {
                    self.previous.extend_from_slice(&self.layer.entries);
                }
                while self.state < self.previous.len() {
                    let (covered, purchase) = &self.previous[self.state];
                    let available = lot.mask & !covered;
                    if self.subset == 0 {
                        self.subset = available
                    }
                    while self.subset != 0 {
                        if left == 0 {
                            return Step::Yield;
                        }
                        left -= 1;
                        let subset = self.subset;
                        self.subset = (subset - 1) & available;
                        if subset.count_ones() as f64 > lot.fields[1] {
                            continue;
                        }
                        let cost = purchase.cost + lot.fields[0];
                        if !safe(cost) {
                            if safe(lot.fields[0]) && safe(self.budget) && cost > self.budget {
                                continue;
                            }
                            return Step::Error(-3.);
                        }
                        if cost > self.budget - self.result.cost {
                            continue;
                        }
                        let mask = covered | subset;
                        if let Some(&j) = self.layer.positions.get(&mask) {
                            if self.layer.entries[j].1.cost < cost {
                                continue;
                            }
                        }
                        let mut options = purchase.options.clone();
                        let mut bits = subset;
                        while bits != 0 {
                            options.push(lot.choices[bits.trailing_zeros() as usize]);
                            bits &= bits - 1;
                        }
                        self.layer
                            .update(mask, Purchase { options, cost }, &self.ids);
                    }
                    self.state += 1;
                }
                self.previous.clear();
                self.state = 0;
                c.lots.pop_front();
                if left == 0 {
                    return Step::Yield;
                }
            }
            let Some(&i) = self.layer.positions.get(&c.mask) else {
                return Step::Impossible;
            };
            let best = &mut self.layer.entries[i].1;
            self.result.cost += best.cost;
            self.result.options.append(&mut best.options);
            self.layer = Layer::start();
            self.components.pop_front();
        }
        Step::Done(std::mem::take(&mut self.result))
    }
}
// No user-supplied handles. Node retains a token only until completion or the
// abort handler in finally. Remove it before resuming so an error cannot leak a job.
thread_local! {static ACTIVE:RefCell<Vec<Option<Search>>>=const{RefCell::new(Vec::new())};}
pub fn run(op: u32, rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    if out.len() < 2 {
        return Err(());
    }
    let mut job = if op == 10 {
        let Some(job) = Search::new(rows, args)? else {
            out[0] = -2.;
            return Ok(1);
        };
        job
    } else {
        let token = index(*args.first().ok_or(())?)?;
        let job = ACTIVE.with(|cell| cell.borrow_mut().get_mut(token).and_then(Option::take));
        if op == 12 {
            return Ok(0);
        }
        job.ok_or(())?
    };
    match job.step() {
        Step::Done(p) => {
            if out.len() < 2 + p.options.len() {
                return Err(());
            }
            out[0] = 1.;
            out[1] = p.cost;
            for (dst, id) in out[2..].iter_mut().zip(&p.options) {
                *dst = *id as f64
            }
            Ok(p.options.len() + 2)
        }
        Step::Yield => {
            out[0] = 0.;
            out[1] = ACTIVE.with(|cell| {
                let mut jobs = cell.borrow_mut();
                let i = jobs.iter().position(Option::is_none).unwrap_or(jobs.len());
                if i == jobs.len() {
                    jobs.push(None)
                }
                jobs[i] = Some(job);
                i as f64
            });
            Ok(2)
        }
        Step::Impossible => {
            out[0] = -1.;
            Ok(1)
        }
        Step::Error(code) => {
            out[0] = code;
            Ok(1)
        }
    }
}

// A wide independent market needs neither the ID strings nor a DP. This proof
// fails closed on any shared lot or tied minimum; the exact allocator then
// resolves aliases, stock and UTF-16 order. Always check the entire market.
pub fn independent(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let (&budget, widths) = args.split_first().ok_or(())?;
    if widths.len() > 16 || out.len() < widths.len() + 2 || rows.len() % 3 != 0 {
        return Err(());
    }
    out[0] = 0.;
    let mut ids = std::collections::HashSet::with_capacity(rows.len() / 3);
    let mut price = 0.;
    let mut pos = 0;
    for (i, &width) in widths.iter().enumerate() {
        let mut best = f64::INFINITY;
        let mut tied = false;
        for _ in 0..index(width)? {
            let row = rows.get(3 * pos..3 * pos + 3).ok_or(())?;
            if !ids.insert(integer(row[0])?) || !safe(row[1]) || row[1] < 0. || !(row[2] >= 1.) {
                return Ok(1);
            }
            if row[1] < best {
                best = row[1];
                tied = false;
                out[2 + i] = pos as f64
            } else if row[1] == best {
                tied = true
            }
            pos += 1;
        }
        if tied || !best.is_finite() {
            return Ok(1);
        }
        price += best;
        if !safe(price) {
            return Ok(1);
        }
    }
    if rows.len() != 3 * pos {
        return Err(());
    }
    out[0] = if price > budget { -1. } else { 1. };
    out[1] = price;
    Ok(widths.len() + 2)
}
