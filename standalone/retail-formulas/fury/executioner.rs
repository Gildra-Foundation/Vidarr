//! Asynchronous Executioner stacks in a fixed-GCD Slayer policy. Count
//! successes in the aura lifetime using the joint PRD law. An old stack
//! never refreshes on a new proc. The count is capped at five. This is
//! exact in the absence of overflow. M70 keeps extra expiration events on
//! overflow, which can later reduce the true count below the capped count.
//! Report the probability of a triggering hit at an already full window
//! as an upper bound on the per-decision overflow probability, not DPS error.
use super::{
    analytical::Failure,
    equipped::Precombat,
    execute::{ExecuteState, ExecutionerProc},
    priority::Action,
    Fury,
};
use crate::{critical::CriticalDamage, markov::conditional::Joint, spell, Error};

const CAP: usize = 5;

/// All moments use a zero aura delay, matching the verification profiles.
#[derive(Clone, Copy, Debug, Default)]
pub struct ExecutionerRates {
    pub uptime: f64,
    pub mean_stacks: f64,
    /// Conditional on an Execute cast, immediately before its main hand.
    pub at_execute: f64,
    /// Already included in the Execute component. After physical armor.
    pub bonus_dps: f64,
    pub overflow_bound: f64,
}

pub(super) struct StackTerms {
    lifetime: u64,
    /// Extra expected Execute damage for (Enrage, count, MH proc).
    bonus: [[[f64; 2]; CAP + 1]; 2],
}

impl Fury {
    pub(super) fn stack_terms(
        &self,
        stats: &Precombat,
        dps: [f64; 2],
        critical: CriticalDamage,
    ) -> Result<StackTerms, Error> {
        self.stack_terms_active(stats, dps, critical, false)
    }

    pub(super) fn stack_terms_active(
        &self,
        stats: &Precombat,
        dps: [f64; 2],
        critical: CriticalDamage,
        recklessness: bool,
    ) -> Result<StackTerms, Error> {
        if spell(445584).and_then(|s| s.max_stacks) != Some(CAP as u16) {
            return Err(Error::Entry);
        }
        let mut bonus = [[[0.; 2]; CAP + 1]; 2];
        for (enraged, rows) in bonus.iter_mut().enumerate() {
            let state = ExecuteState {
                enraged: enraged != 0,
                recklessness,
                ..Default::default()
            };
            let baseline = self.execute(stats, dps, critical, state)?.expected_damage();
            for (k, values) in rows.iter_mut().enumerate() {
                let active = ExecuteState {
                    executioner: k as u8,
                    ..state
                };
                for (value, outcome) in values
                    .iter_mut()
                    .zip([ExecutionerProc::None, ExecutionerProc::Immediate])
                {
                    *value = self
                        .execute_with_proc(stats, dps, critical, active, outcome)?
                        .expected_damage()
                        - baseline;
                }
            }
        }
        Ok(StackTerms {
            lifetime: self.executioner_duration_ms()? * 1000,
            bonus,
        })
    }
}

impl StackTerms {
    pub(super) fn expected_bonus(&self, enraged: bool, stacks: u8, chance: f64) -> f64 {
        let [miss, hit] = self.bonus[usize::from(enraged)][usize::from(stacks)];
        miss + chance * (hit - miss)
    }

    pub(super) fn rates<const K: usize>(
        &self,
        joint: &Joint<K>,
        rows: &[(Action, bool)],
        gcd: u64,
        delay: u64,
        physical: f64,
    ) -> Result<ExecutionerRates, Failure> {
        let mass = joint
            .mass
            .iter()
            .map(|x| x.iter().sum::<f64>())
            .collect::<Vec<_>>();
        let hits = joint.successes();
        self.evaluate(
            rows,
            gcd,
            delay,
            physical,
            &mass,
            &hits,
            |delayed, requests| joint.tails::<CAP>(delayed, requests),
        )
    }

    pub(super) fn marked_rates<G, const N: usize>(
        &self,
        joint: &crate::markov::feedback::Projected<G, N>,
        rows: &[(Action, bool)],
        gcd: u64,
        delay: u64,
        physical: f64,
    ) -> Result<ExecutionerRates, Failure> {
        self.evaluate(
            rows,
            gcd,
            delay,
            physical,
            &joint.mass,
            &joint.hits,
            |delayed, requests| {
                crate::markov::marked::tails::<CAP>(&joint.mass, &joint.edges, delayed, requests)
            },
        )
    }

    fn evaluate(
        &self,
        rows: &[(Action, bool)],
        gcd: u64,
        delay: u64,
        physical: f64,
        mass: &[f64],
        hits: &[f64],
        count: impl FnOnce(
            &[bool],
            &[(usize, bool)],
        )
            -> Result<Vec<Vec<crate::markov::window::Tails<CAP>>>, crate::markov::Error>,
    ) -> Result<ExecutionerRates, Failure> {
        let duration = self.lifetime;
        if gcd == 0
            || gcd <= delay
            || duration <= gcd
            || rows.len() != mass.len()
            || rows.len() != hits.len()
        {
            return Err(Error::Stats.into());
        }
        // At offset t a success k decisions ago is still live iff
        // k*gcd+t < lifetime + impact_delay. Within a GCD each family
        // has one expiry boundary. A new Rampage proc starts at delay.
        let window = |t: u64| {
            let all = (duration - t - 1) / gcd;
            let late = (duration + delay - t - 1) / gcd;
            (all as usize, late != all)
        };
        let mut cuts = vec![0, delay, duration % gcd, (duration + delay) % gcd, gcd];
        cuts.sort_unstable();
        cuts.dedup();
        let requests = cuts[..cuts.len() - 1]
            .iter()
            .map(|&t| window(t))
            .collect::<Vec<_>>();
        let delayed = rows
            .iter()
            .map(|r| r.0 == Action::Rampage)
            .collect::<Vec<_>>();
        let tails = count(&delayed, &requests)?;
        let mut result = ExecutionerRates::default();
        let mut execute_mass = 0.;
        for (i, &(action, enraged)) in rows.iter().enumerate() {
            let impact = if delayed[i] { delay } else { 0 };
            let hit = hits[i];
            for (segment, w) in cuts.windows(2).zip(&tails) {
                let [start, end] = [segment[0], segment[1]];
                let share = (end - start) as f64 / gcd as f64;
                let active = &w[i];
                let applied = start >= impact;
                if start == impact {
                    result.overflow_bound += active.hit[CAP - 1];
                }
                // P(N+I >= k) = P(N>=k) + P(N=k-1 and I=1).
                let mut prev_hit = hit;
                for k in 0..CAP {
                    let p = active.mass[k]
                        + if applied {
                            prev_hit - active.hit[k]
                        } else {
                            0.
                        };
                    if k == 0 {
                        result.uptime += share * p;
                    }
                    result.mean_stacks += share * p;
                    prev_hit = active.hit[k];
                }
            }
            if action == Action::Execute {
                let before = &tails[0][i];
                let base = mass[i];
                execute_mass += base;
                result.at_execute += before.mass.iter().sum::<f64>();
                let (mut prev, mut prev_hit) = (base, hit);
                for k in 0..=CAP {
                    let p = before.mass.get(k).copied().unwrap_or(0.);
                    let both = before.hit.get(k).copied().unwrap_or(0.);
                    let success = prev_hit - both;
                    let failure = prev - p - success;
                    let [normal, proc] = self.bonus[enraged as usize][k];
                    result.bonus_dps += failure * normal + success * proc;
                    (prev, prev_hit) = (p, both);
                }
            }
        }
        if execute_mass > 0. {
            result.at_execute /= execute_mass;
        }
        result.bonus_dps *= physical * 1e6 / gcd as f64;
        if !result.bonus_dps.is_finite()
            || !(0. ..=1. + 1e-10).contains(&result.uptime)
            || !(0. ..=CAP as f64 + 1e-10).contains(&result.mean_stacks)
            || !(0. ..=CAP as f64 + 1e-10).contains(&result.at_execute)
        {
            return Err(Error::Stats.into());
        }
        Ok(result)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::markov::{conditional::Kernel, rates, Outcome};
    #[test]
    fn integer_lifetime_expires_before_the_next_hand_and_proc_buffs_only_offhand() {
        let base = rates::balance(0, |_| {
            Ok::<_, crate::markov::Error>(vec![Outcome {
                next: 0,
                probability: 1.,
                seconds: 1.,
                rewards: [1.],
            }])
        })
        .unwrap();
        let k = [Kernel {
            chance: [0.5],
            miss: [0],
            reset: 0,
        }];
        let joint = base
            .joint(&k, |_| Ok::<_, crate::markov::Error>((0, 0.)))
            .unwrap();
        // p=1/2, lifetime 2 GCDs. Before an Execute, only last GCD's
        // proc can remain. MH+OH add 3 per old stack and OH adds 1 per
        // new proc. Time-average coverage is 1-P(no procs in two trials).
        let row = std::array::from_fn(|i| [3. * i as f64, 3. * i as f64 + 1.]);
        let terms = StackTerms {
            lifetime: 2_000_000,
            bonus: [row; 2],
        };
        let result = terms
            .rates(&joint, &[(Action::Execute, false)], 1_000_000, 900_000, 0.7)
            .unwrap();
        assert_eq!(result.at_execute, 0.5);
        assert_eq!(result.uptime, 0.75);
        assert_eq!(result.mean_stacks, 1.);
        assert_eq!(result.bonus_dps, 1.4);
        assert_eq!(result.overflow_bound, 0.);
    }

    #[test]
    fn delayed_impact_and_fractional_expiry_preserve_stack_seconds() {
        let base = rates::balance(0, |i| {
            Ok::<_, crate::markov::Error>(vec![Outcome {
                next: 1 - i,
                probability: 1.,
                seconds: 1.,
                rewards: [1.],
            }])
        })
        .unwrap();
        let k = [
            Kernel {
                chance: [1.],
                miss: [0],
                reset: 0,
            },
            Kernel {
                chance: [0.],
                miss: [0],
                reset: 0,
            },
        ];
        let joint = base
            .joint(&k, |i| Ok::<_, crate::markov::Error>((i, 0.)))
            .unwrap();
        // Rampage hits after 0.9s and gives 1.5s, covering the next
        // Execute entirely at its start and 0.4s of the next Rampage.
        let terms = StackTerms {
            lifetime: 1_500_000,
            bonus: [[[0.; 2]; CAP + 1]; 2],
        };
        let result = terms
            .rates(
                &joint,
                &[(Action::Rampage, false), (Action::Execute, true)],
                1_000_000,
                900_000,
                1.,
            )
            .unwrap();
        assert_eq!(result.at_execute, 1.);
        assert_eq!(result.uptime, 0.75);
        assert_eq!(result.mean_stacks, 0.75);
    }
}
