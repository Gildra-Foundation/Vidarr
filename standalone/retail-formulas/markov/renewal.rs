//! A damage modifier with two charges and one shared refreshable lifetime.
//! On the grant rows let pi be the stationary mass and q the part arriving
//! with at least one charge. A grant leaves mass pi with >=1 and q with 2.
//! For the first-return kernels F_k (within the lifetime, k spends before
//! the return), q = pi F_0 + q F_1. Two spends clear both charges.
//! Evaluate these sparse matrix polynomials without forming a dense return
//! kernel or augmenting the transition graph with an age dimension.

use super::{rates::Balance, Error, TOL};

#[derive(Clone, Copy, Debug)]
pub(crate) enum Step {
    Grant,
    /// Expected unmodified reward on this row, before spending one charge.
    Spend(f64),
    Other,
}

/// Lower solution and distance to the upper solution, initially [0, pi].
/// Iterating both prevents accepting q=0 in an ambiguous grant-spend cycle.
#[derive(Clone, Copy, Default)]
struct Bound {
    mass: f64,
    width: f64,
}

impl Bound {
    fn add(&mut self, p: f64, from: Self) {
        self.mass += p * from.mass;
        self.width += p * from.width;
    }
}

#[derive(Clone, Copy, Default)]
struct Flow {
    first: Bound,  // at least one charge
    second: Bound, // both charges
}

impl Flow {
    fn empty(self) -> bool {
        self.first.mass == 0.
            && self.first.width == 0.
            && self.second.mass == 0.
            && self.second.width == 0.
    }
}

/// Each edge must take one common decision interval. The caller supplies
/// the last active age in intervals, e.g. (duration_us - 1) / gcd_us.
/// The modifier must have no feedback on the base law. Returns reward per
/// second weighted by charge count (no damage coefficient) and L1 residual.
pub(crate) fn two_charges<S, const N: usize>(
    base: &Balance<S, N>,
    rows: &[Step],
    active_steps: usize,
) -> Result<(f64, f64), Error> {
    let n = base.states.len();
    if rows.len() != n
        || rows
            .iter()
            .any(|r| matches!(r, Step::Spend(x) if !x.is_finite() || *x < 0.))
    {
        return Err(Error::InvalidLaw);
    }
    let grants: Vec<_> = (0..n)
        .filter(|&i| matches!(rows[i], Step::Grant) && base.mass[i] > 0.)
        .collect();
    if active_steps == 0 || grants.is_empty() || !rows.iter().any(|r| matches!(r, Step::Spend(_))) {
        return Ok((0., 0.));
    }

    // Balance stores consecutive rows. Only rows with live mass need a
    // matrix product. Each destination is entered once per polynomial degree.
    let edges: Vec<_> = base.edges.chunk_by(|a, b| a.0 == b.0).collect();
    let mut current = vec![Flow::default(); n];
    let mut next = current.clone();
    let mut support = Vec::new();
    let mut pending = Vec::new();
    let mut q = vec![Bound::default(); n];
    let mut rhs = q.clone();
    let mut grant_mass = 0.;
    for &i in &grants {
        q[i].width = base.mass[i];
        grant_mass += base.mass[i];
    }

    for _ in 0..512 {
        for &i in &grants {
            current[i] = Flow {
                first: Bound {
                    mass: base.mass[i],
                    width: 0.,
                },
                second: q[i],
            };
            support.push(i);
        }
        let mut reward = 0.;
        for age in 0..=active_steps {
            for i in support.drain(..) {
                let mut from = std::mem::take(&mut current[i]);
                match rows[i] {
                    Step::Grant if age > 0 => {
                        rhs[i].add(1., from.first);
                        continue;
                    }
                    Step::Spend(value) => {
                        reward += value * (from.first.mass + from.second.mass);
                        from.first = from.second;
                        from.second = Bound::default();
                    }
                    _ => {}
                }
                if age == active_steps || from.empty() {
                    continue;
                }
                for &(_, j, p) in edges[i] {
                    let to = &mut next[j as usize];
                    let was_empty = to.empty();
                    to.first.add(p, from.first);
                    to.second.add(p, from.second);
                    if was_empty && !to.empty() {
                        pending.push(j as usize);
                    }
                }
            }
            std::mem::swap(&mut current, &mut next);
            std::mem::swap(&mut support, &mut pending);
            if support.is_empty() {
                break;
            }
        }

        let mut residual = 0.;
        let mut width = 0.;
        let mut excess = 0.;
        for &i in &grants {
            let image = std::mem::take(&mut rhs[i]);
            residual += (image.mass - q[i].mass).abs();
            width += q[i].width;
            excess += (image.mass + image.width - base.mass[i]).max(0.);
            q[i] = image;
        }
        if excess > 1e-10 {
            return Err(Error::NonUniqueOrIllConditioned);
        }
        if residual <= TOL && width <= TOL * grant_mass {
            let rate = reward / base.mean_seconds;
            if !rate.is_finite() {
                return Err(Error::NonFiniteRate);
            }
            return Ok((rate, residual));
        }
    }
    Err(Error::NonUniqueOrIllConditioned)
}

#[cfg(test)]
mod tests {
    use super::{Step::*, *};
    use crate::markov::{rates, stationary, Outcome};

    fn base(graph: &[&[(usize, f64)]]) -> Balance<usize, 0> {
        rates::balance(0, |i| {
            Ok::<_, Error>(
                graph[i]
                    .iter()
                    .map(|&(next, probability)| Outcome {
                        next,
                        probability,
                        seconds: 1.25,
                        rewards: [],
                    })
                    .collect(),
            )
        })
        .unwrap()
    }

    #[test]
    fn first_return_agrees_with_explicit_charge_and_age_distribution() {
        let graph: &[&[(usize, f64)]] = &[
            &[(1, 0.35), (3, 0.4), (0, 0.25)],
            &[(1, 0.4), (2, 0.6)],
            &[(3, 0.5), (4, 0.5)],
            &[(0, 0.2), (4, 0.8)],
            &[(0, 0.9), (2, 0.1)],
        ];
        let actions = [Grant, Other, Spend(230.), Grant, Spend(17.)];
        let b = base(graph);
        let rows: Vec<_> = b.states.iter().map(|&i| actions[i]).collect();
        for limit in 0..=7 {
            let reference = stationary((0usize, 0usize, 0usize), |(i, count, left)| {
                let (charges, duration, amount) = match actions[i] {
                    Grant => ((count + 1).min(2), limit, 0.),
                    Spend(x) => (
                        count.saturating_sub(1),
                        left.saturating_sub(1),
                        x * count as f64,
                    ),
                    Other => (count, left.saturating_sub(1), 0.),
                };
                let (c, l) = if charges == 0 || duration == 0 {
                    (0, 0)
                } else {
                    (charges, duration)
                };
                graph[i]
                    .iter()
                    .map(|&(j, probability)| Outcome {
                        next: (j, c, l),
                        probability,
                        seconds: 1.25,
                        rewards: [amount],
                    })
                    .collect()
            })
            .unwrap();
            let (rate, residual) = two_charges(&b, &rows, limit).unwrap();
            assert!((rate - reference.rates[0]).abs() < 1e-9);
            assert!(residual <= TOL);
        }
    }

    #[test]
    fn last_active_decision_cap_refresh_and_one_at_a_time_consumption() {
        let b = base(&[
            &[(1, 1.)],
            &[(2, 1.)],
            &[(3, 1.)],
            &[(4, 1.)],
            &[(5, 1.)],
            &[(0, 1.)],
        ]);
        let rows = [Grant, Grant, Grant, Other, Spend(10.), Spend(40.)];
        for (limit, total) in [(0, 0.), (1, 0.), (2, 20.), (3, 60.), (20, 60.)] {
            let (rate, _) = two_charges(&b, &rows, limit).unwrap();
            assert!((rate * 7.5 - total).abs() < 1e-10);
        }
    }

    #[test]
    fn rejects_nonunique_charge_balance_and_bad_rows() {
        let b = base(&[&[(1, 1.)], &[(0, 1.)]]);
        let rows = [Grant, Spend(1.)];
        assert_eq!(
            two_charges(&b, &rows, 2),
            Err(Error::NonUniqueOrIllConditioned)
        );
        assert_eq!(two_charges(&b, &rows, 1).unwrap().0, 0.4);
        assert_eq!(two_charges(&b, &[Spend(1.), Other], 2).unwrap().0, 0.);
        assert_eq!(two_charges(&b, &[Grant], 2), Err(Error::InvalidLaw));
        assert_eq!(
            two_charges(&b, &[Grant, Spend(f64::NAN)], 1),
            Err(Error::InvalidLaw)
        );
    }
}
