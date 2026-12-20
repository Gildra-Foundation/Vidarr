//! Derive the bounded warmup from immutable group metadata. These proposals
//! never remove anything from full traversal. Receipts are allocated by the
//! asynchronous subset solver before accepting a proposed outfit.
use super::{index, retail_equip, weights, Result};
use std::collections::BTreeSet;
const EQUIP: usize = 8;
const META: usize = 5;
const STATS: usize = 35;
const FULL: usize = 1;
const LEVEL: usize = 2;
const MEASURED: usize = 3;
const JOINT: usize = 4;
const POSITIVE: usize = 5;
const VALUE: usize = 6;
const GREEDY: usize = 7;
const NEIGHBOR: usize = 8;
const OUTFIT: usize = 9;
const PAIR: usize = 10;

struct Proposals<'a> {
    out: &'a mut [f64],
    n: usize,
}
impl Proposals<'_> {
    fn add(&mut self, tag: usize, mut choices: Vec<usize>) -> Result<()> {
        if tag != GREEDY && choices.len() < 3 {
            return Ok(());
        }
        if tag != GREEDY {
            choices.sort_unstable()
        }
        let n = choices.len();
        let dst = self.out.get_mut(self.n..self.n + 2 + n).ok_or(())?;
        dst[0] = tag as f64;
        dst[1] = n as f64;
        for (x, i) in dst[2..].iter_mut().zip(choices) {
            *x = i as f64
        }
        self.n += 2 + n;
        Ok(())
    }
    fn pair(&mut self, a: usize, b: usize, repair: bool, score: f64) -> Result<()> {
        self.out
            .get_mut(self.n..self.n + 6)
            .ok_or(())?
            .copy_from_slice(&[
                PAIR as f64,
                4.,
                a as f64,
                b as f64,
                u8::from(repair) as f64,
                score,
            ]);
        self.n += 6;
        Ok(())
    }
}
struct Market<'a> {
    slots: Vec<Vec<usize>>,
    rows: Vec<&'a [f64]>,
    base: &'a [f64],
    config: &'a [f64],
    weights: &'a [f64],
    estimates: Vec<Option<f64>>,
}
impl<'a> Market<'a> {
    // Config: spec, equipped count, offhand lock, base DPS, budget, weight
    // length, seed enabled, level seed, observed seed, joint pairs.
    fn parse(data: &'a [f64], args: &'a [f64]) -> Result<Self> {
        if args.len() < 10 {
            return Err(());
        }
        let n = index(args[1])?;
        let w = index(args[5])?;
        if n > data.len() / EQUIP || !matches!(w, 0 | 18 | 24 | 28) || args.len() < 10 + w {
            return Err(());
        }
        let weights = &args[10..10 + w];
        let (base, data) = data.split_at(n * EQUIP);
        let width = META + EQUIP + if w > 0 { STATS } else { 0 };
        if data.len() % width != 0 {
            return Err(());
        }
        let rows: Vec<_> = data.chunks_exact(width).collect();
        let mut slots = vec![Vec::<usize>::new(); 16];
        let mut estimates = vec![None; rows.len()];
        for (i, row) in rows.iter().enumerate() {
            slots.get_mut(index(row[0])?).ok_or(())?.push(i);
            if !row[1..META].iter().all(|v| v.is_finite()) || row[4] <= 0. {
                return Err(());
            }
            if w != 0 {
                let mut out = [0.];
                if weights::estimate(&row[META + EQUIP..], weights, &mut out)? == 1 {
                    estimates[i] = Some(out[0])
                }
            }
        }
        slots.retain(|s| !s.is_empty());
        for slot in &mut slots {
            slot.sort_by(|&a, &b| rows[b][1].partial_cmp(&rows[a][1]).unwrap());
        }
        Ok(Self {
            slots,
            rows,
            base,
            config: args,
            weights,
            estimates,
        })
    }
    fn compatible(&self, choices: &[usize]) -> Result<bool> {
        let mut rows = Vec::with_capacity(self.base.len() + choices.len() * EQUIP);
        rows.extend_from_slice(self.base);
        for &i in choices {
            rows.extend_from_slice(&self.rows[i][META..META + EQUIP])
        }
        let mut output = vec![0.; 3 + rows.len() / EQUIP];
        retail_equip::loadout(
            &rows,
            &[1., self.config[0], self.config[1], self.config[2]],
            &mut output,
        )?;
        Ok(output[0] == 0.)
    }
    fn joint(&self, choices: &[usize]) -> Result<Option<f64>> {
        if choices.iter().any(|&i| self.estimates[i].is_none()) {
            return Ok(None);
        }
        let mut rows = Vec::with_capacity(choices.len() * STATS);
        for &i in choices {
            rows.extend_from_slice(&self.rows[i][META + EQUIP..])
        }
        let mut value = [0.];
        if weights::estimate(&rows, self.weights, &mut value)? == 0 {
            return Ok(None);
        }
        for &i in choices {
            value[0] += self.rows[i][1] - self.estimates[i].ok_or(())?
        }
        Ok(Some(value[0]))
    }
    fn propose(&self, out: &mut Proposals) -> Result<()> {
        let rows = &self.rows;
        let base = self.config[3];
        let mut top: Vec<_> = self.slots.iter().map(|s| s[0]).collect();
        top.sort_by(|&a, &b| rows[b][1].partial_cmp(&rows[a][1]).unwrap().then(a.cmp(&b)));
        while top.len() >= 3 {
            out.add(FULL, top.clone())?;
            top.pop();
        }
        if self.config[7] != 0. {
            let mut ranked = self.slots.clone();
            for slot in &mut ranked {
                slot.sort_by(|&a, &b| {
                    rows[b][2]
                        .total_cmp(&rows[a][2])
                        .then(rows[a][4].total_cmp(&rows[b][4]))
                        .then(a.cmp(&b))
                });
            }
            ranked.sort_by(|a, b| rows[a[0]][4].total_cmp(&rows[b[0]][4]));
            let mut picked = Vec::new();
            let mut remaining = self.config[4];
            for slot in ranked {
                for i in slot {
                    if rows[i][4] > remaining {
                        continue;
                    }
                    picked.push(i);
                    if self.compatible(&picked)? {
                        remaining -= rows[i][4];
                        break;
                    }
                    picked.pop();
                }
            }
            out.add(LEVEL, picked)?;
        }
        if self.config[8] != 0. {
            let observed = self
                .slots
                .iter()
                .map(|s| {
                    *s.iter()
                        .max_by(|&&a, &&b| rows[a][3].total_cmp(&rows[b][3]).then(b.cmp(&a)))
                        .unwrap()
                })
                .collect();
            out.add(MEASURED, observed)?;
        }
        if !self.weights.is_empty() {
            let mut fixed = Vec::new();
            let mut choices = Vec::new();
            for slot in &self.slots {
                let eligible: Vec<_> = slot
                    .iter()
                    .take(2)
                    .copied()
                    .filter(|&i| self.estimates[i].is_some())
                    .collect();
                if eligible.is_empty() {
                    fixed.push(slot[0])
                } else {
                    choices.push(eligible)
                }
            }
            if choices.len() >= 2 {
                let mut ids: Vec<_> = choices.iter().map(|s| s[0]).collect();
                for (j, pair) in choices.iter().enumerate() {
                    if pair.len() != 2 {
                        continue;
                    }
                    let score = self.joint(&ids)?;
                    ids[j] = pair[1];
                    let alternative = self.joint(&ids)?;
                    if !matches!((score,alternative),(Some(a),Some(b)) if b>a) {
                        ids[j] = pair[0]
                    }
                }
                ids.extend(fixed);
                out.add(JOINT, ids)?;
            }
        }
        let gain = |i: usize| (rows[i][1] - base) / rows[i][4];
        let mut positive: Vec<_> = self
            .slots
            .iter()
            .map(|s| s[0])
            .filter(|&i| rows[i][1] > base)
            .collect();
        out.add(POSITIVE, positive.clone())?;
        if !self.weights.is_empty() && positive.len() >= 4 {
            let weakest = positive
                .iter()
                .enumerate()
                .min_by(|(_, a), (_, b)| gain(**a).total_cmp(&gain(**b)))
                .ok_or(())?
                .0;
            positive.remove(weakest);
            out.add(VALUE, positive)?;
        }
        let mut greedy: Vec<_> = self
            .slots
            .iter()
            .flat_map(|s| s.iter().take(2).copied())
            .filter(|&i| rows[i][1] > base)
            .collect();
        greedy.sort_by(|&a, &b| gain(b).total_cmp(&gain(a)).then(a.cmp(&b)));
        out.add(GREEDY, greedy)
    }
    fn alternatives(&self, first: &[f64], out: &mut Proposals) -> Result<()> {
        let first: Vec<_> = first.iter().map(|&x| index(x)).collect::<Result<_>>()?;
        if first.len() > 16 || first.iter().any(|&i| i >= self.rows.len()) {
            return Err(());
        }
        let mut neighbors = Vec::new();
        for slot in &self.slots {
            if slot.len() < 2 {
                continue;
            }
            let Some(j) = first
                .iter()
                .position(|&id| self.rows[id][0] == self.rows[slot[0]][0])
            else {
                continue;
            };
            let mut alt = first.clone();
            alt[j] = if alt[j] == slot[0] { slot[1] } else { slot[0] };
            if let Some(score) = self.joint(&alt)? {
                neighbors.push((score, alt))
            }
        }
        neighbors.sort_by(|a, b| b.0.total_cmp(&a.0));
        for (_, ids) in neighbors {
            out.add(NEIGHBOR, ids)?
        }
        if self.slots.len() >= 3
            && self
                .slots
                .iter()
                .fold(1usize, |x, s| x.saturating_mul(s.len()))
                <= 8
        {
            let mut outfits = vec![Vec::new()];
            for slot in &self.slots {
                outfits = outfits
                    .into_iter()
                    .flat_map(|prefix| {
                        slot.iter().map(move |&i| {
                            let mut p = prefix.clone();
                            p.push(i);
                            p
                        })
                    })
                    .collect();
            }
            for ids in outfits {
                out.add(OUTFIT, ids)?
            }
        }
        Ok(())
    }
    fn pairs(&self, out: &mut Proposals) -> Result<()> {
        let mut priority = BTreeSet::new();
        for slot in &self.slots {
            priority.extend(slot.iter().take(2).copied());
            for &i in slot {
                if !self.compatible(&[i])? {
                    priority.insert(i);
                    break;
                }
            }
        }
        let priority: Vec<_> = priority
            .into_iter()
            .map(|i| self.compatible(&[i]).map(|ok| (i, ok)))
            .collect::<Result<_>>()?;
        for (j, &(a, left)) in priority.iter().enumerate() {
            for &(b, right) in &priority[j + 1..] {
                if self.rows[a][0] == self.rows[b][0] || !self.compatible(&[a, b])? {
                    continue;
                }
                let mut score = self.rows[a][1] / 2. + self.rows[b][1] / 2.;
                if self.config[9] != 0. {
                    if let Some(combined) = self.joint(&[a, b])? {
                        score = (combined + self.config[3]) / 2.
                    }
                }
                out.pair(a, b, !left || !right, score)?;
            }
        }
        Ok(())
    }
}

pub fn run(op: u32, data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let market = Market::parse(data, args)?;
    let mut result = Proposals { out, n: 0 };
    if op == 25 {
        if args[6] != 0. {
            market.propose(&mut result)?
        }
        market.pairs(&mut result)?;
    } else if !market.weights.is_empty() {
        market.alternatives(&args[10 + market.weights.len()..], &mut result)?;
    }
    Ok(result.n)
}
