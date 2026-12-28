//! First available decision after a Bladestorm lock. Integrate every
//! unsuccessful retry away. The residual wait alone can alter the next
//! state, including any white contacts and aura expirations along the way.
use super::{Error, Failure, Ticket};
use std::sync::OnceLock;

const MS: u64 = 3000;
const SUPPORT: usize = 200;
const MAX_LOCK: usize = 4000;

#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub enum SlayerPoll {
    #[default]
    AtDeadline,
    FixedMs(u8),
    /// Sensitivity control. Replace the first successful poll by its mean.
    Mean,
    /// Use the full renewal distribution, sharing one table across builds.
    Distributed,
}

struct Row {
    cumulative: [f64; SUPPORT],
    mean_ms: u64,
}

fn interval() -> [f64; SUPPORT] {
    // M70 player.cpp:344–351. Positive floor(N(100,10²)) ms. Zero
    // intervals renew immediately, so condition on a positive interval.
    // The upper tail beyond 200 ms is < 4e-24. Integrate each 1 ms bin
    // with the same four-point Gauss-Legendre rule as the off-hand delay.
    let mut mass = std::array::from_fn(|i| {
        let mid = (i as f64 + 1.5 - 100.) / 10.;
        let density = |z: f64| (-0.5 * z * z).exp();
        let pair = |x: f64| density(mid - x / 20.) + density(mid + x / 20.);
        0.34785484513745385 * pair(0.8611363115940526)
            + 0.6521451548625461 * pair(0.3399810435848563)
    });
    let total = mass.iter().sum::<f64>();
    for p in &mut mass {
        *p /= total;
    }
    mass
}

fn table() -> &'static [Row] {
    static TABLE: OnceLock<Vec<Row>> = OnceLock::new();
    TABLE.get_or_init(|| {
        let p = interval();
        let mut residual = p;
        let mut rows = Vec::with_capacity(MAX_LOCK);
        // R(t,k) = P(first retry at or after t is at t+k).
        // R(1,k)=p(k+1). For t+1, an early success at t must renew.
        // R(t+1,k) = R(t,k+1) + R(t,0) p(k+1).
        for t in 1..=MAX_LOCK {
            let mut cdf = residual;
            let mut total = 0.;
            let mut mean = 0.;
            for (k, v) in cdf.iter_mut().enumerate() {
                mean += *v * (t + k) as f64;
                total += *v;
                *v = total;
            }
            for v in &mut cdf {
                *v /= total;
            }
            rows.push(Row {
                cumulative: cdf,
                mean_ms: (mean / total).round() as u64,
            });
            let renew = residual[0];
            residual.copy_within(1.., 0);
            residual[SUPPORT - 1] = 0.;
            for (v, w) in residual.iter_mut().zip(&p) {
                *v += renew * w;
            }
        }
        rows
    })
}

pub(super) fn visit(
    mode: SlayerPoll,
    wait: u64,
    remaining: u64,
    draw: &mut Option<Ticket>,
    mut emit: impl FnMut(u64, f64, &mut Option<Ticket>) -> Result<(), Failure>,
) -> Result<(), Failure> {
    if wait == 0 {
        return Err(Error::Stats.into());
    }
    let t = wait.div_ceil(MS);
    if t * MS >= remaining {
        return emit(remaining, 1., draw);
    }
    let row = table().get((t - 1) as usize).ok_or(Error::Stats)?;
    if mode == SlayerPoll::Mean {
        return emit(row.mean_ms * MS, 1., draw);
    }
    let cdf = &row.cumulative;
    if let Some(ticket) = draw {
        let u = ticket.0.min(1.0_f64.next_down());
        let k = cdf.partition_point(|&v| v <= u);
        let start = if k == 0 { 0. } else { cdf[k - 1] };
        ticket.0 = ((u - start) / (cdf[k] - start)).min(1.0_f64.next_down());
        return emit((t + k as u64) * MS, 1., draw);
    }
    let mut prev = 0.;
    for (k, &end) in cdf.iter().enumerate() {
        let duration = (t + k as u64) * MS;
        if duration >= remaining {
            return emit(remaining, 1. - prev, draw);
        }
        if end > prev {
            emit(duration, end - prev, draw)?;
        }
        if end == 1. {
            break;
        }
        prev = end;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn crossing_law_matches_independent_first_step_expectations() {
        let p = interval();
        let mean = p
            .iter()
            .enumerate()
            .map(|(i, x)| (i + 1) as f64 * x)
            .sum::<f64>();
        assert!((mean - 99.5).abs() < 1e-10);
        let mut waits = vec![0.];
        for t in 1..=MAX_LOCK {
            let expected = mean
                + (1..=SUPPORT.min(t - 1))
                    .map(|k| p[k - 1] * waits[t - k])
                    .sum::<f64>();
            waits.push(expected);
            let mut actual = 0.;
            let mut mass = 0.;
            visit(
                SlayerPoll::Distributed,
                t as u64 * MS,
                5000 * MS,
                &mut None,
                |dt, q, _| {
                    assert!(dt >= t as u64 * MS && q > 0.);
                    mass += q;
                    actual += dt as f64 * q / MS as f64;
                    Ok(())
                },
            )
            .unwrap();
            assert!((mass - 1.).abs() < 1e-12 && (actual - expected).abs() < 1e-8);
            assert!((table()[t - 1].mean_ms as f64 - expected).abs() <= 0.5 + 1e-10);
        }
    }

    #[test]
    fn terminal_mass_merges_and_a_ticket_retains_its_conditional_position() {
        let mut mass = 0.;
        let mut terminal = 0;
        visit(
            SlayerPoll::Distributed,
            100 * MS,
            112 * MS,
            &mut None,
            |dt, p, _| {
                assert!(dt <= 112 * MS);
                terminal += usize::from(dt == 112 * MS);
                mass += p;
                Ok(())
            },
        )
        .unwrap();
        assert_eq!(terminal, 1);
        assert!((mass - 1.).abs() < 1e-12);
        for u in [0., 0.312, 0.939, 1.0_f64.next_down()] {
            visit(
                SlayerPoll::Distributed,
                683 * MS,
                900 * MS,
                &mut Some(Ticket(u)),
                |dt, p, r| {
                    let k = (dt / MS - 683) as usize;
                    let c = &table()[682].cumulative;
                    let start = if k > 0 { c[k - 1] } else { 0. };
                    let offset = r.as_ref().unwrap().0;
                    assert_eq!(p, 1.);
                    assert!((0. ..1.).contains(&offset));
                    assert!((u - (start + (c[k] - start) * offset)).abs() < 1e-14);
                    Ok(())
                },
            )
            .unwrap();
        }
    }
}
