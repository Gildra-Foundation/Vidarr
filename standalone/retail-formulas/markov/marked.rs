//! Count tails on a stationary chain where success can change the next
//! state. Edges carry joint transition and mark probabilities conditional
//! on their source. Keep parallel marked and unmarked edges distinct.
use super::{window::Tails, Error, TOL};

/// X_k[i] is the joint probability of row i and at least k past marks.
/// For each extra full decision in the window, X'_k = FᵀX_k + SᵀX_{k-1},
/// X_0 = mass. F and S contain unmarked and marked transitions. A request
/// (m, true) counts m full decisions plus just the delayed marks on the
/// preceding decision. The mark on the current row is never in the window.
pub(crate) fn tails<const C: usize>(
    mass: &[f64],
    edges: &[(u32, u32, f64, bool)],
    delayed: &[bool],
    requests: &[(usize, bool)],
) -> Result<Vec<Vec<Tails<C>>>, Error> {
    let n = mass.len();
    if n == 0 || C == 0 || delayed.len() != n || requests.is_empty() {
        return Err(Error::InvalidLaw);
    }
    // Two rolling blocks, output (including each Vec header), row checks.
    // Match window.rs's storage ceiling without allocating by window length.
    let width = 2 * C as u128 + 3;
    if requests.iter().any(|r| r.0 > 4096)
        || width * (1 + requests.len() as u128) > 90_000_000 / n as u128
    {
        return Err(Error::TooManyStates);
    }
    if mass.iter().any(|p| !(0. ..=1.).contains(p)) || (mass.iter().sum::<f64>() - 1.).abs() > TOL {
        return Err(Error::InvalidLaw);
    }
    let mut chance = vec![0.; n];
    let mut outgoing = vec![0.; n];
    let mut incoming = vec![0.; n];
    for &(i, j, p, marked) in edges {
        let (i, j) = (i as usize, j as usize);
        if i >= n || j >= n || !(0. ..=1.).contains(&p) {
            return Err(Error::InvalidLaw);
        }
        outgoing[i] += p;
        incoming[j] += mass[i] * p;
        if marked {
            chance[i] += p;
        }
    }
    if outgoing.iter().any(|p| (p - 1.).abs() > TOL) {
        return Err(Error::InvalidLaw);
    }
    let residual: f64 = incoming.iter().zip(mass).map(|(x, y)| (x - y).abs()).sum();
    if residual > 1e-10 {
        return Err(Error::NonUniqueOrIllConditioned);
    }
    drop(outgoing);
    drop(incoming);

    let mut values = vec![Vec::new(); requests.len()];
    let mut current = vec![[0.; C]; n];
    let mut next = vec![[0.; C]; n];
    for extra in [false, true] {
        let Some(limit) = requests.iter().filter(|r| r.1 == extra).map(|r| r.0).max() else {
            continue;
        };
        if extra {
            // Partial oldest decision. A delayed success belongs to its
            // source, but the accumulated mass belongs to its destination.
            current.fill([0.; C]);
            for &(i, j, p, marked) in edges {
                if marked && delayed[i as usize] {
                    current[j as usize][0] += mass[i as usize] * p;
                }
            }
        }
        for m in 0..=limit {
            for (r, value) in requests.iter().zip(&mut values) {
                if *r == (m, extra) {
                    // The complete state fixes the next success chance,
                    // including any feedback of earlier marks on the policy.
                    *value = current
                        .iter()
                        .zip(&chance)
                        .map(|(&mass, &p)| Tails {
                            mass,
                            hit: mass.map(|v| v * p),
                        })
                        .collect();
                }
            }
            if m == limit {
                break;
            }
            next.fill([0.; C]);
            for &(i, j, p, marked) in edges {
                let source = &current[i as usize];
                let target = &mut next[j as usize];
                let dst = if marked {
                    target[0] += p * mass[i as usize];
                    &mut target[1..]
                } else {
                    &mut target[..]
                };
                for (to, &from) in dst.iter_mut().zip(source) {
                    *to += p * from;
                }
            }
            std::mem::swap(&mut current, &mut next);
        }
    }
    Ok(values)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::markov::{conditional::Kernel, rates, Outcome};

    #[test]
    fn a_mark_selects_the_next_row_and_the_oldest_mark_depends_on_its_source() {
        // A mark always leads to row 0. Only row 1 is delayed. In a
        // partial oldest row the counted mass is therefore 1/2 * 3/4.
        let edges = [
            (0, 0, 0.25, true),
            (1, 0, 0.75, true),
            (0, 1, 0.75, false),
            (1, 1, 0.25, false),
        ];
        let windows = [(2, false), (0, true), (1, true), (0, false), (1, true)];
        let result = tails::<3>(&[0.5; 2], &edges, &[false, true], &windows).unwrap();
        let full = [[0.5, 0.125, 0.], [0.375, 0., 0.]];
        let partial = [[0.375, 0., 0.], [0.; 3]];
        let both = [[0.5, 0.09375, 0.], [0.28125, 0., 0.]];
        let expected = [full, partial, both, [[0.; 3]; 2], both];
        for (window, rows) in result.iter().zip(expected) {
            for (i, row) in rows.into_iter().enumerate() {
                assert_eq!(window[i].mass, row);
                assert_eq!(window[i].hit, row.map(|p| p * [0.25, 0.75][i]));
            }
        }
    }

    #[test]
    fn parallel_edges_to_the_same_state_keep_their_marks() {
        let edges = [(0, 0, 0.25, true), (0, 0, 0.75, false)];
        let r = tails::<1>(&[1.], &edges, &[true], &[(2, true), (3, false)]).unwrap();
        for w in r {
            assert_eq!(w[0].mass, [1. - 0.75_f64.powi(3)]);
            assert_eq!(w[0].hit, [w[0].mass[0] * 0.25]);
        }
    }

    #[test]
    fn expanded_marked_graph_agrees_with_a_conditional_joint_law() {
        let base = rates::balance(0usize, |i| {
            Ok::<_, Error>(vec![Outcome {
                next: 1 - i,
                probability: 1.,
                seconds: 1.,
                rewards: [1.],
            }])
        })
        .unwrap();
        let kernels = [
            Kernel {
                chance: [0.25, 0.5, 0.],
                miss: [1, 1, 0],
                reset: 2,
            },
            Kernel {
                chance: [0.375, 0.75, 0.25],
                miss: [1, 1, 0],
                reset: 0,
            },
        ];
        let joint = base.joint(&kernels, |i| Ok::<_, Error>((i, 0.))).unwrap();
        let requests = [(0, true), (1, false), (3, true), (12, false), (12, true)];
        let expected = joint.tails::<5>(&[true, false], &requests).unwrap();
        let mut edges = Vec::new();
        for &(i, j, p) in joint.edges {
            let kernel = joint.laws[i as usize];
            for (k, h) in kernel.chance.into_iter().enumerate() {
                let from = 3 * i + k as u32;
                edges.push((from, 3 * j + u32::from(kernel.reset), p * h, true));
                edges.push((from, 3 * j + u32::from(kernel.miss[k]), p * (1. - h), false));
            }
        }
        let delayed = [true, true, true, false, false, false];
        let result = tails::<5>(joint.mass.as_flattened(), &edges, &delayed, &requests).unwrap();
        for (window, reference) in result.iter().zip(expected) {
            for (rows, r) in window.chunks_exact(3).zip(reference) {
                for k in 0..5 {
                    let mass: f64 = rows.iter().map(|t| t.mass[k]).sum();
                    let hit: f64 = rows.iter().map(|t| t.hit[k]).sum();
                    assert!((mass - r.mass[k]).abs() < 1e-12);
                    assert!((hit - r.hit[k]).abs() < 1e-12);
                }
            }
        }
    }

    #[test]
    fn rejects_bad_indices_probabilities_rows_stationarity_and_storage() {
        let valid = [(0, 0, 1., true)];
        let check = |m: &[f64], edges: &[_], d: &[bool], q: &[_]| tails::<1>(m, edges, d, q).err();
        let q = [(2, true)];
        let bad = Some(Error::InvalidLaw);
        for edge in [
            (1, 0, 1., true),
            (0, 1, 1., true),
            (0, 0, f64::NAN, false),
            (0, 0, -0.5, true),
            (0, 0, 0.9, false),
        ] {
            assert_eq!(check(&[1.], &[edge], &[true], &q), bad);
        }
        assert_eq!(check(&[1.], &valid, &[], &q), bad);
        assert_eq!(check(&[1.], &valid, &[true], &[]), bad);
        assert_eq!(check(&[f64::NAN], &valid, &[true], &q), bad);
        assert_eq!(check(&[0.5], &valid, &[true], &q), bad);
        assert_eq!(tails::<0>(&[1.], &valid, &[true], &q).err(), bad);
        let swap = [(0, 1, 1., true), (1, 0, 1., false)];
        assert_eq!(
            check(&[0.4, 0.6], &swap, &[true, false], &q),
            Some(Error::NonUniqueOrIllConditioned)
        );
        assert_eq!(
            check(&[1.], &valid, &[false], &[(usize::MAX, false)]),
            Some(Error::TooManyStates)
        );
    }
}
