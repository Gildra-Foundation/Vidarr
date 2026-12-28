//! Exact white impacts for the variable attack-speed clock. The clock
//! supplies the due hands and checks the shared ICD at the impact itself.
use super::{AutoAttacks, Error, Outcome, ResultKind};
use crate::fury::rage::Rage;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Impact {
    Main,
    Off,
    Both,
}

#[derive(Clone, Copy, Debug, Default)]
pub struct Edge {
    pub main_hit: bool,
    pub off_hit: bool,
    pub trigger: bool,
    pub probability: f64,
    /// Exact gain before the resource cap.
    pub rage: Rage,
    /// Mean raw damage conditional on this edge.
    pub damage: f64,
}

#[derive(Clone, Copy, Debug, Default)]
pub struct Law {
    edges: [Edge; 7],
    len: usize,
    /// Expected raw damage of the entire impact. Use this once, or the
    /// conditional edge rewards if later processing depends on who hit.
    pub damage: f64,
}

impl Law {
    pub fn edges(&self) -> &[Edge] {
        &self.edges[..self.len]
    }
}

// An unscheduled hand contributes the identity to the joint product.
const ABSENT: [Outcome; 1] = [Outcome {
    kind: ResultKind::Miss,
    probability: 1.,
    damage: 0.,
    rage: 0.,
}];

impl AutoAttacks {
    /// Compile once per snapshot, schedule and eligibility. M70
    /// sc_warrior.cpp:2122–2125,8363–8365. Spell 382946 always procs on
    /// an eligible white crit. Simultaneous crits start the shared ICD once.
    /// `eligible` means the talent is selected and the ICD is ready, even
    /// when the previous attack-speed buff is still active.
    pub fn wild(&self, impact: Impact, eligible: bool) -> Result<Law, Error> {
        let main: &[Outcome] = if impact == Impact::Off {
            &ABSENT
        } else {
            &self.main.outcomes
        };
        let off: &[Outcome] = if impact == Impact::Main {
            &ABSENT
        } else {
            &self.off.outcomes
        };
        for hand in [main, off] {
            if hand.iter().any(|o| {
                !(0. ..=1.).contains(&o.probability) || !o.damage.is_finite() || o.damage < 0.
            }) || (hand.iter().map(|o| o.probability).sum::<f64>() - 1.).abs() > 1e-10
            {
                return Err(Error::Stats);
            }
        }
        let mut law = Law::default();
        for &m in main {
            for &o in off {
                let p = m.probability * o.probability;
                if p == 0. {
                    continue;
                }
                let main_hit = m.kind != ResultKind::Miss;
                let off_hit = o.kind != ResultKind::Miss;
                let trigger =
                    eligible && (m.kind == ResultKind::Crit || o.kind == ResultKind::Crit);
                // One double miss, then two slots per nonempty hit mask.
                // Sum products directly, including very small crit masses.
                let mask = usize::from(main_hit) + 2 * usize::from(off_hit);
                let edge = &mut law.edges[2 * mask - usize::from(trigger)];
                let rage = Rage::from_points(m.rage + o.rage)?;
                if edge.probability == 0. {
                    *edge = Edge {
                        main_hit,
                        off_hit,
                        trigger,
                        rage,
                        ..Edge::default()
                    };
                } else if edge.rage != rage {
                    // This reduction relies on Fury granting the same rage
                    // for a normal and critical hit of each hand.
                    return Err(Error::Stats);
                }
                edge.probability += p;
                edge.damage += p * (m.damage + o.damage);
            }
        }
        for i in 0..law.edges.len() {
            let mut edge = law.edges[i];
            if edge.probability > 0. {
                law.damage += edge.damage;
                edge.damage /= edge.probability;
                law.edges[law.len] = edge;
                law.len += 1;
            }
        }
        if !law.damage.is_finite() {
            return Err(Error::Overflow);
        }
        Ok(law)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        fury::{auto_attacks::Active, Fury},
        stock::Weapon,
    };
    use std::collections::BTreeMap;

    fn tables(crit: f64, enraged: bool) -> AutoAttacks {
        let f = Fury::new(&[(112224, 2), (112272, 1), (112281, 1)]).unwrap();
        let mut stats = f.precombat("dwarf", &[], false).unwrap();
        stats.crit = crit;
        let main = Weapon {
            min: 100.,
            max: 140.,
            speed: 3.6,
            dps: 120. / 3.6,
        };
        let off = Weapon {
            min: 60.,
            max: 100.,
            speed: 2.6,
            dps: 80. / 2.6,
        };
        f.auto_attacks(
            "dwarf",
            &stats,
            [&main, &off],
            Active {
                enraged,
                recklessness: true,
                wild_strikes: true,
                ..Default::default()
            },
        )
        .unwrap()
    }

    fn close(actual: f64, expected: f64) {
        assert!(
            (actual - expected).abs() <= 1e-12 * expected.abs(),
            "{actual} != {expected}"
        );
    }

    #[test]
    fn all_schedules_match_the_nine_outcome_law_at_and_between_caps() {
        use ResultKind::{Crit, Miss};
        for crit in [0., 1e-10, 0.3, 0.81, 0.95, 1., 1.1] {
            for enraged in [false, true] {
                let autos = tables(crit, enraged);
                for impact in [Impact::Main, Impact::Off, Impact::Both] {
                    for ready in [false, true] {
                        let law = autos.wild(impact, ready).unwrap();
                        // Marginalize an unscheduled hand over all its possible
                        // results, retaining only the scheduled hand's reward.
                        let mut expected = BTreeMap::new();
                        for pair in autos.joint().into_iter().filter(|p| p.probability > 0.) {
                            let (m, o, rage, damage) = match impact {
                                Impact::Both => {
                                    (pair.main, pair.off, pair.rage_twentieths(), pair.damage)
                                }
                                Impact::Main => {
                                    let hand = autos
                                        .main
                                        .outcomes
                                        .iter()
                                        .find(|r| r.kind == pair.main)
                                        .unwrap();
                                    (pair.main, Miss, hand.rage_twentieths(), hand.damage)
                                }
                                Impact::Off => {
                                    let hand = autos
                                        .off
                                        .outcomes
                                        .iter()
                                        .find(|r| r.kind == pair.off)
                                        .unwrap();
                                    (Miss, pair.off, hand.rage_twentieths(), hand.damage)
                                }
                            };
                            let key = (m != Miss, o != Miss, ready && [m, o].contains(&Crit), rage);
                            let entry = expected.entry(key).or_insert((0., 0.));
                            entry.0 += pair.probability;
                            entry.1 += pair.probability * damage;
                        }
                        close(law.damage, expected.values().map(|e| e.1).sum());
                        close(law.edges().iter().map(|e| e.probability).sum(), 1.);
                        for e in law.edges() {
                            let key = (e.main_hit, e.off_hit, e.trigger, u32::from(e.rage.units()));
                            let (p, reward) = expected.remove(&key).unwrap();
                            close(e.probability, p);
                            close(e.damage, reward / p);
                        }
                        assert!(expected.is_empty());
                    }
                }
            }
        }
    }

    #[test]
    fn reject_invalid_hit_tables_and_inconsistent_crit_rage() {
        let mut autos = tables(0.3, false);
        autos.main.outcomes[0].probability = f64::NAN;
        assert!(autos.wild(Impact::Main, true).is_err());
        let mut autos = tables(0.3, false);
        autos.main.outcomes[2].rage += 1.;
        assert!(autos.wild(Impact::Both, false).is_err());
    }

    #[test]
    fn double_crit_procs_once_and_a_double_miss_never_procs() {
        let autos = tables(0.3, false);
        let ready = autos.wild(Impact::Both, true).unwrap();
        let locked = autos.wild(Impact::Both, false).unwrap();
        assert_eq!((ready.edges().len(), locked.edges().len()), (7, 4));
        close(ready.damage, locked.damage);
        let mut proc = 0.;
        for e in ready.edges().iter().filter(|e| e.trigger) {
            assert!(e.rage.points() > 0.);
            proc += e.probability;
        }
        close(proc, 1. - 0.7 * 0.7);
        assert!(locked.edges().iter().all(|e| !e.trigger));
    }
}
