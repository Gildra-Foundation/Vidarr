//! Factor a regular first-passage product at its absorbing columns.
//! For every physical degree d, all residual cooldowns have exactly
//! the same transition and passive reward laws. Keeping their joint
//! exits E_d suffices: V_(d+1) = V_d K_d - E_d. No independence of
//! resources, cooldown credit or passive marks is assumed.
use super::{Balance, Columns, Error, MAX_LINKS};
use std::collections::btree_map::Entry;

impl<S: Copy, M: Copy, const N: usize> Balance<S, M, N> {
    /// Prove that a rolling duration cannot cross the cut, even on a
    /// path whose probability would underflow. Addition and saturation
    /// are monotone, so one maximum per structural coefficient suffices.
    /// Express each grant and the duration of one degree in the same units.
    pub(crate) fn require_expired(
        &self,
        unit: u64,
        add: impl Fn(&[f64; N]) -> u64,
    ) -> Result<(), Error> {
        let Some(clock) = &self.product.credit else {
            return Ok(());
        };
        let mut blocks = vec![vec![0u64; self.states.len()]; self.product.delays + 1];
        for (index, k) in self.product.factors.iter().enumerate() {
            for degree in k.degrees.clone() {
                let (front, rest) = blocks.split_first_mut().unwrap();
                for (i, slot) in self.product.indices(degree) {
                    let row = &k.rows[slot];
                    let left = std::mem::take(&mut front[i])
                        .checked_add(add(&self.product.rewards[row.mean as usize].1))
                        .ok_or(Error::InvalidLaw)?
                        .saturating_sub(unit.saturating_mul(u64::from(row.delay)));
                    if left == 0 {
                        continue;
                    }
                    let stride = clock.nodes[degree].stride[clock.classes[index][slot]];
                    if stride == 0 {
                        return Err(Error::InvalidLaw);
                    }
                    let dest = &mut rest[stride - 1];
                    for &(j, _) in self.product.edges(row) {
                        dest[j as usize] = dest[j as usize].max(left);
                    }
                }
                blocks.rotate_left(1);
            }
        }
        Ok(())
    }

    /// The caller guarantees that the boundary mark is determined by
    /// the last 'memory' physical rows. The stronger finite-memory
    /// assumption need not hold for intermediate additive rewards.
    /// The boundary update may omit quantities proven to expire at
    /// every exit. The second pass still uses the full mark law.
    pub(crate) fn observe_regular<L: Ord + Copy, E: From<Error>, const K: usize>(
        &self,
        reset: L,
        memory: usize,
        mut boundary: impl FnMut(S, M, &[f64; N], L) -> Result<L, E>,
        mut row: impl FnMut(S, M, &[f64; N], u64, L) -> Result<(L, [f64; K]), E>,
    ) -> Result<[f64; K], E> {
        let Some(clock) = &self.product.credit else {
            return self.observe_periodic(reset, memory, row);
        };
        if clock.costs.iter().any(|s| s.delay != 1) {
            return self.observe_periodic(reset, memory, row);
        }
        let support = &self.product.support;
        let ranks: Vec<_> = support.iter().map(|s| s.ranks()).collect();
        let initial = support[0].indices().map(|i| self.mass[i]).collect();
        let n = self.states.len();
        let count = clock.nodes.last().ok_or(Error::InvalidLaw)?.age + 1;
        let mut exits = vec![Columns::new(); count];
        self.advance_marks(
            &ranks,
            Columns::from([(reset, initial)]),
            support.len().saturating_sub(memory),
            None,
            Some(&mut exits),
            &mut |s, m, r, _, mark| Ok::<_, E>((boundary(s, m, r, mark)?, [])),
        )?;
        // Boundary E = sum E_d. Its physical marginal must agree with
        // the independently solved renewal distribution.
        let mut source = Columns::new();
        let mut residual = self.mass.clone();
        let mut cells = 0;
        for exit in &exits {
            for (&mark, column) in exit {
                let target = match source.entry(mark) {
                    Entry::Vacant(e) => {
                        cells += n;
                        if cells > MAX_LINKS {
                            return Err(Error::TooManyStates.into());
                        }
                        e.insert(vec![0.; n])
                    }
                    Entry::Occupied(e) => e.into_mut(),
                };
                for (i, &p) in support[0].indices().zip(column) {
                    target[i] += p;
                    residual[i] -= p;
                }
            }
        }
        let mut defect = residual.iter().map(|v| v.abs()).sum::<f64>();
        let mut totals = [0.; K];
        let mut degree = 0;
        for (index, k) in self.product.factors.iter().enumerate() {
            while degree < k.degrees.end {
                let d = clock.nodes[degree].age;
                let start = degree;
                while degree < k.degrees.end && clock.nodes[degree].age == d {
                    degree += 1;
                }
                // Every source uses this same kernel. The support union
                // removes numerical dust left on structurally absent rows.
                let mut live = vec![false; n];
                for mask in &support[start..degree] {
                    for i in mask.indices() {
                        live[i] = true;
                    }
                }
                let mut next = Columns::new();
                for (mark, column) in source {
                    for (i, p) in column.into_iter().enumerate() {
                        if p == 0. {
                            continue;
                        }
                        if p < 0. || !live[i] {
                            defect += p.abs();
                            continue;
                        }
                        let r = &k.rows[i];
                        let (after, reward) = row(
                            self.states[i],
                            self.modes[index],
                            &self.product.rewards[r.mean as usize].1,
                            1,
                            mark,
                        )?;
                        for (v, w) in totals.iter_mut().zip(reward) {
                            *v += p * w;
                        }
                        let dest = match next.entry(after) {
                            Entry::Vacant(e) => {
                                cells += n;
                                if cells > MAX_LINKS {
                                    return Err(Error::TooManyStates.into());
                                }
                                e.insert(vec![0.; n])
                            }
                            Entry::Occupied(e) => e.into_mut(),
                        };
                        for &(j, q) in self.product.edges(r) {
                            dest[j as usize] += p * q;
                        }
                    }
                    cells -= n;
                }
                for (mark, column) in std::mem::take(&mut exits[d]) {
                    if let Some(dest) = next.get_mut(&mark) {
                        for (i, p) in support[0].indices().zip(column) {
                            dest[i] -= p;
                        }
                    } else {
                        defect += column.iter().sum::<f64>();
                    }
                }
                source = next;
            }
        }
        defect += source.into_values().flatten().map(f64::abs).sum::<f64>();
        if !defect.is_finite() || defect > 1e-10 {
            return Err(Error::NonUniqueOrIllConditioned.into());
        }
        let rates = totals.map(|v| v / self.seconds);
        if rates.iter().any(|v| !v.is_finite()) {
            return Err(Error::NonFiniteRate.into());
        }
        Ok(rates)
    }
}
