//! Apply one sparse physical row to a contiguous strip of credit
//! coefficients at once. Identical transitions are reused across the
//! entire strip. A hole in the structural support always contains zero.
//! The sparse product remains available for very fine credit lattices.
use super::{Product, MAX_LINKS};

struct Span {
    state: usize,
    lo: usize,
    cut: usize,
    hi: usize,
    shift: usize,
}
pub(super) struct Strips {
    layers: Vec<(usize, Vec<Span>)>,
    width: usize,
    current: Vec<f64>,
    next: Vec<f64>,
}

fn gcd(mut a: u64, mut b: u64) -> u64 {
    while b != 0 {
        (a, b) = (b, a % b);
    }
    a
}

impl Strips {
    pub(super) fn new<const N: usize>(product: &Product<N>, n: usize) -> Option<Self> {
        let c = product.credit.as_ref()?;
        // This two-buffer contraction assumes each source reaches the
        // next physical degree or the cut. Longer holds use sparse strides.
        if c.costs.iter().any(|s| s.delay != 1) {
            return None;
        }
        let step = c.costs.iter().map(|s| s.saved).fold(0, gcd);
        if step == 0 {
            return None;
        }
        let deadline = c.nodes.first()?.left;
        let width = usize::try_from(deadline.div_ceil(step)).ok()?;
        if width > MAX_LINKS / (2 * n) {
            return None;
        }
        let mut layers = Vec::new();
        let mut bounds = vec![(width, 0usize); n];
        let mut occupied = 0usize;
        let mut columns = 0usize;
        let mut rows = 0usize;
        for (index, k) in product.factors.iter().enumerate() {
            let mut d = k.degrees.start;
            while d < k.degrees.end {
                let age = c.nodes[d].age;
                let remaining = deadline - age as u64 * product.unit;
                while d < k.degrees.end && c.nodes[d].age == age {
                    let col = ((remaining - c.nodes[d].left) / step) as usize;
                    for i in product.support[d].indices() {
                        let b = &mut bounds[i];
                        b.0 = b.0.min(col);
                        b.1 = col + 1;
                        occupied += 1;
                    }
                    d += 1;
                }
                let limit = remaining.saturating_sub(product.unit).div_ceil(step) as usize;
                let mut spans = Vec::new();
                for (i, b) in bounds.iter_mut().enumerate() {
                    let (lo, hi) = std::mem::replace(b, (width, 0));
                    if hi == 0 {
                        continue;
                    }
                    rows += 1;
                    if rows > MAX_LINKS / 8 {
                        return None;
                    }
                    let shift = usize::try_from(c.costs[c.classes[index][i]].saved / step).ok()?;
                    let cut = limit.saturating_sub(shift).clamp(lo, hi);
                    columns += hi - lo;
                    spans.push(Span {
                        state: i,
                        lo,
                        cut,
                        hi,
                        shift,
                    });
                }
                layers.push((index, spans));
            }
        }
        // Avoid expanding an extremely sparse support.
        if columns > occupied * 4 {
            return None;
        }
        Some(Self {
            layers,
            width,
            current: vec![0.; n * width],
            next: vec![0.; n * width],
        })
    }

    pub(super) fn apply<const N: usize>(&mut self, p: &Product<N>, x: &[f64]) -> Vec<f64> {
        let w = self.width;
        for i in p.support[0].indices() {
            self.current[i * w] = x[i];
        }
        let mut boundary = vec![0.; x.len()];
        for (band, spans) in &self.layers {
            let k = &p.factors[*band];
            for &Span {
                state,
                lo,
                cut,
                hi,
                shift,
            } in spans
            {
                let start = state * w;
                let src = &mut self.current[start + lo..start + hi];
                let (live, expired) = src.split_at(cut - lo);
                let mass = expired.iter().sum::<f64>();
                for &(j, prob) in p.edges(&k.rows[state]) {
                    let j = j as usize;
                    if !live.is_empty() {
                        let off = j * w + lo + shift;
                        let dst = &mut self.next[off..off + live.len()];
                        for (out, &v) in dst.iter_mut().zip(live.iter()) {
                            *out += v * prob;
                        }
                    }
                    boundary[j] += mass * prob;
                }
                // Restore the entire reachable support for buffer reuse.
                src.fill(0.);
            }
            std::mem::swap(&mut self.current, &mut self.next);
        }
        boundary
    }
}
