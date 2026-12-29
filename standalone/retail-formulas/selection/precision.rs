//! Choose one fresh confirmation size before seeing any of its observations.
//! The caller supplies nonnegative leader margins in its own objective units.
//! A square-root projection estimates work. It never certifies a result.

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum PrecisionError {
    InvalidInput,
    Overflow,
}

/// Compare every challenger, including the status quo if it is not first.
/// A tie with zero variance still requires the maximum budget. Do not ignore
/// invalid later rows just because an earlier row already needs that budget.
pub fn confirmation(
    groups: usize,
    width: f64,
    margins: impl IntoIterator<Item = (f64, f64)>,
) -> Result<Option<usize>, PrecisionError> {
    use PrecisionError::*;
    if groups < 2 || !width.is_finite() || width <= 0. {
        return Err(InvalidInput);
    }
    let short = width / std::f64::consts::SQRT_2;
    let mut factor = 0;
    for (lead, se) in margins {
        if !lead.is_finite() || lead < 0. || !se.is_finite() || se < 0. {
            return Err(InvalidInput);
        }
        let bound = width * se;
        if !bound.is_finite() {
            return Err(Overflow);
        }
        if lead <= short * se {
            factor = 4;
        } else if lead <= bound {
            factor = factor.max(2);
        }
    }
    match factor {
        0 => Ok(None),
        _ => groups.checked_mul(factor).map(Some).ok_or(Overflow),
    }
}

#[cfg(test)]
mod tests {
    use super::{confirmation as next, PrecisionError::*};

    #[test]
    fn both_cutoffs_require_strict_separation() {
        let short = 3.2 / std::f64::consts::SQRT_2;
        for (lead, se, count) in [
            (0., 0., Some(28)),
            (0.25, 0., None),
            (short, 1., Some(28)),
            (short.next_up(), 1., Some(14)),
            (3.2, 1., Some(14)),
            (3.2_f64.next_up(), 1., None),
            (11., 4., Some(14)),
        ] {
            assert_eq!(next(7, 3.2, [(lead, se)]), Ok(count));
        }
        assert_eq!(next(7, 3.2, []), Ok(None));
    }

    #[test]
    fn reject_invalid_inputs_even_after_a_tie() {
        assert_eq!(next(1, 3.2, []), Err(InvalidInput));
        let bad = [-0.5, f64::NAN, f64::INFINITY, f64::NEG_INFINITY];
        for v in bad.into_iter().chain([0.]) {
            assert_eq!(next(2, v, []), Err(InvalidInput));
        }
        for v in bad {
            for pair in [(v, 0.), (1., v)] {
                assert_eq!(next(2, 3.2, [(0., 0.), pair]), Err(InvalidInput));
            }
        }
        assert_eq!(next(9, 3.2, [(1., f64::MAX)]), Err(Overflow));
        let limit = usize::MAX / 2;
        assert_eq!(next(limit, 3.2, [(2.8, 1.)]), Ok(Some(2 * limit)));
        assert_eq!(next(limit, 3.2, [(2., 1.)]), Err(Overflow));
        assert_eq!(next(limit + 1, 3.2, [(2.8, 1.)]), Err(Overflow));
    }

    #[test]
    fn hardest_pair_controls_the_budget_in_any_order_or_units() {
        let mut state = 57917_u64;
        let mut draw = || {
            state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
            (state >> 32) as usize
        };
        for _ in 0..2048 {
            let n = 2 + draw() % 8192;
            let mut rows: Vec<_> = (0..draw() % 9)
                .map(|_| ((draw() % 120) as f64, (draw() % 32) as f64))
                .collect();
            // Compare squared margins to exact rational thresholds 16/5
            // and 16/(5 sqrt(2)) for integer inputs of this size.
            let clear = |k| rows.iter().all(|&(d, s)| k * 25. * d * d > 256. * s * s);
            let budget = if clear(1.) {
                None
            } else if clear(2.) {
                Some(2 * n)
            } else {
                Some(4 * n)
            };
            assert_eq!(next(n, 3.2, rows.iter().copied()), Ok(budget));
            rows.reverse();
            assert_eq!(
                next(n, 3.2, rows.iter().map(|(d, s)| (d * 8., s * 8.))),
                Ok(budget)
            );
        }
    }
}
