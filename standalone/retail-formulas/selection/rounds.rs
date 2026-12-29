//! A bounded sequence of paired comparisons for a frozen shortlist.
//! The caller supplies one (nonnegative lead, paired SE) per challenger.
//! Spend the final budget only if the second independent look is still close.
use super::precision::{confirmation, PrecisionError};

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Round {
    Check,
    Refine,
    Final,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Plan {
    initial: usize,
    last: Option<usize>,
    focus: bool,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Decision {
    pub unresolved: bool,
    pub next_groups: Option<usize>,
}

impl Plan {
    /// Reserve [0,N), [N,3N) or [N,5N), then optionally [5N,5N+F).
    /// Leave the unused tail of a short second look untouched so that
    /// overlapping shortlists can share one disjoint final sample.
    pub fn new(initial: usize, last: Option<usize>) -> Result<Self, PrecisionError> {
        use PrecisionError::*;
        if initial < 2 {
            return Err(InvalidInput);
        }
        let offset = initial.checked_mul(5).ok_or(Overflow)?;
        if last.is_some_and(|n| n <= 4 * initial) {
            return Err(InvalidInput);
        }
        let total = offset.checked_add(last.unwrap_or(0)).ok_or(Overflow)?;
        u32::try_from(total).map_err(|_| Overflow)?;
        Ok(Self {
            initial,
            last,
            focus: false,
        })
    }

    pub fn initial(self) -> usize {
        self.initial
    }

    pub fn final_groups(self) -> Option<usize> {
        self.last
    }

    /// At most 15 pairs of six finalists per look. Two-sided normal
    /// tail times 30 or 45 stays below 0.05. This is a noise diagnostic,
    /// not a guarantee of normality or coverage for an entire market.
    pub fn width(self) -> f64 {
        if self.last.is_some() {
            3.3
        } else {
            3.2
        }
    }

    /// Permit elimination only after the second full comparison. Even
    /// with fewer participants the original simultaneous width is kept.
    pub fn with_final_focus(self) -> Result<Self, PrecisionError> {
        if self.last.is_none() {
            return Err(PrecisionError::InvalidInput);
        }
        Ok(Self {
            focus: true,
            ..self
        })
    }

    pub fn focuses_final(self) -> bool {
        self.focus
    }

    /// The caller also keeps mandatory references, including the current
    /// leader. A challenger can leave only after strict paired separation.
    /// Use the same rule as decide, even on a tie with zero variance.
    pub fn keep_for_final(self, lead: f64, se: f64) -> Result<bool, PrecisionError> {
        if !self.focus {
            return Err(PrecisionError::InvalidInput);
        }
        Ok(confirmation(self.initial, self.width(), [(lead, se)])?.is_some())
    }

    pub fn decide(
        self,
        round: Round,
        observed: usize,
        margins: impl IntoIterator<Item = (f64, f64)>,
    ) -> Result<Decision, PrecisionError> {
        use PrecisionError::*;
        let n = self.initial;
        let valid = match round {
            Round::Check => observed == n,
            Round::Refine => observed == 2 * n || observed == 4 * n,
            Round::Final => self.last == Some(observed),
        };
        if !valid {
            return Err(InvalidInput);
        }
        let mut count = 0;
        // Only the pilot uses the projected length. For subsequent
        // samples the same boundary gives the separation test alone.
        let projected = confirmation(n, self.width(), margins.into_iter().inspect(|_| count += 1))?;
        if count > 5 {
            return Err(InvalidInput);
        }
        let unresolved = projected.is_some();
        let next_groups = match round {
            Round::Check => projected,
            Round::Refine if unresolved => self.last,
            _ => None,
        };
        Ok(Decision {
            unresolved,
            next_groups,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::{Decision, Plan, PrecisionError::*, Round::*};

    #[test]
    fn exact_boundaries_and_preflight() {
        let max = u32::MAX as usize;
        assert_eq!(Plan::new(0, None), Err(InvalidInput));
        assert_eq!(Plan::new(1, Some(11)), Err(InvalidInput));
        assert_eq!(Plan::new(2, Some(8)), Err(InvalidInput));
        assert_eq!(Plan::new(2, Some(7)), Err(InvalidInput));
        let short = Plan::new(2, Some(9)).unwrap();
        assert_eq!((short.initial(), short.final_groups()), (2, Some(9)));
        assert_eq!(Plan::new(usize::MAX, None), Err(Overflow));
        assert_eq!(Plan::new(2, Some(usize::MAX)), Err(Overflow));
        assert!(Plan::new(max / 5, None).is_ok());
        assert_eq!(Plan::new(max / 5 + 1, None), Err(Overflow));
        assert!(Plan::new(2, Some(max - 10)).is_ok());
        assert_eq!(Plan::new(2, Some(max - 9)), Err(Overflow));
    }

    #[test]
    fn rejects_wrong_depth_and_invalid_challengers_at_every_look() {
        let plan = Plan::new(7, Some(64)).unwrap();
        for (round, depth) in [(Check, 7), (Refine, 14), (Refine, 28), (Final, 64)] {
            for other in [0, depth - 1, depth + 1] {
                assert_eq!(plan.decide(round, other, []), Err(InvalidInput));
            }
            assert_eq!(plan.decide(round, depth, [(0., 0.); 6]), Err(InvalidInput));
            assert_eq!(
                plan.decide(round, depth, [(0., 0.), (1., -1.)]),
                Err(InvalidInput)
            );
            assert_eq!(
                plan.decide(round, depth, [(0., 0.), (1., f64::MAX)]),
                Err(Overflow)
            );
            assert_eq!(
                plan.decide(round, depth, []),
                Ok(Decision {
                    unresolved: false,
                    next_groups: None
                })
            );
        }
        assert_eq!(
            Plan::new(7, None).unwrap().decide(Final, 64, []),
            Err(InvalidInput)
        );
    }

    #[test]
    fn outcome_depends_on_the_declared_number_of_looks() {
        let basic = Plan::new(8, None).unwrap();
        let extended = Plan::new(8, Some(123)).unwrap();
        assert_eq!((basic.width(), extended.width()), (3.2, 3.3));
        assert!(!basic.decide(Check, 8, [(3.25, 1.)]).unwrap().unresolved);
        assert_eq!(
            extended.decide(Check, 8, [(3.25, 1.)]).unwrap().next_groups,
            Some(16)
        );
        for n in [16, 32] {
            let at = [(3.3, 1.)];
            assert_eq!(
                extended.decide(Refine, n, at),
                Ok(Decision {
                    unresolved: true,
                    next_groups: Some(123)
                })
            );
            assert_eq!(
                extended.decide(Refine, n, [(3.3_f64.next_up(), 1.)]),
                Ok(Decision {
                    unresolved: false,
                    next_groups: None
                })
            );
            assert_eq!(
                basic.decide(Refine, n, [(0., 0.)]),
                Ok(Decision {
                    unresolved: true,
                    next_groups: None
                })
            );
        }
        assert_eq!(
            extended.decide(Final, 123, [(0., 0.)]),
            Ok(Decision {
                unresolved: true,
                next_groups: None
            })
        );
    }

    #[test]
    fn elimination_needs_a_declared_third_block_and_valid_margins() {
        let two = Plan::new(4, None).unwrap();
        let all = Plan::new(4, Some(17)).unwrap();
        assert_eq!(two.with_final_focus(), Err(InvalidInput));
        for plan in [two, all] {
            assert!(!plan.focuses_final());
            assert_eq!(plan.keep_for_final(0., 0.), Err(InvalidInput));
        }
        let plan = all.with_final_focus().unwrap();
        assert!(plan.focuses_final());
        assert_eq!(plan.final_groups(), Some(17));
        assert_eq!(plan.initial(), 4);
        assert_eq!(plan.width(), all.width());
        for v in [-1., f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
            assert_eq!(plan.keep_for_final(v, 1.), Err(InvalidInput));
            assert_eq!(plan.keep_for_final(1., v), Err(InvalidInput));
        }
        assert_eq!(plan.keep_for_final(1., f64::MAX), Err(Overflow));
        assert_eq!(plan.keep_for_final(0., 0.), Ok(true));
        assert_eq!(plan.keep_for_final(f64::MIN_POSITIVE, 0.), Ok(false));
        assert_eq!(plan.keep_for_final(3.3, 1.), Ok(true));
        assert_eq!(plan.keep_for_final(3.3_f64.next_up(), 1.), Ok(false));
    }

    #[test]
    fn focus_retains_exactly_the_unresolved_pairs_in_any_units() {
        for lead in 0..128 {
            for se in 0..64 {
                let plan = Plan::new(2 + lead, Some(600))
                    .unwrap()
                    .with_final_focus()
                    .unwrap();
                let expected = 10 * lead <= 33 * se;
                for scale in [0.125, 1., 1024.] {
                    let d = lead as f64 * scale;
                    let s = se as f64 * scale;
                    assert_eq!(plan.keep_for_final(d, s), Ok(expected));
                    for n in [2 * plan.initial(), 4 * plan.initial()] {
                        let outcome = plan.decide(Refine, n, [(d, s)]).unwrap();
                        assert_eq!(outcome.next_groups, expected.then_some(600));
                    }
                }
            }
        }
    }

    #[test]
    fn squared_integer_margins_match_all_three_looks() {
        let mut state = 731553_u64;
        let mut draw = || {
            state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
            state >> 32
        };
        for _ in 0..4096 {
            let n = 2 + draw() as usize % 8192;
            let f = 4 * n + 1 + draw() as usize % 32768;
            let plan = Plan::new(n, Some(f)).unwrap();
            let pairs: Vec<_> = (0..1 + draw() % 5)
                .map(|_| (draw() % 300, draw() % 64))
                .collect();
            let clear = |k: u64| pairs.iter().all(|&(d, s)| k * 100 * d * d > 1089 * s * s);
            let projected = if clear(1) {
                None
            } else if clear(2) {
                Some(2 * n)
            } else {
                Some(4 * n)
            };
            for (round, depth, next) in [
                (Check, n, projected),
                (Refine, 2 * n, projected.map(|_| f)),
                (Refine, 4 * n, projected.map(|_| f)),
                (Final, f, None),
            ] {
                let rows = pairs.iter().rev().map(|&(a, b)| (a as f64, b as f64));
                assert_eq!(
                    plan.decide(round, depth, rows),
                    Ok(Decision {
                        unresolved: !clear(1),
                        next_groups: next
                    })
                );
            }
        }
    }
}
