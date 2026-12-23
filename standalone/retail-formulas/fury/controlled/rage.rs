//! Single-target tests/rage.simc policy. Integrate Enrage analytically
//! conditional on a sampled history of swings and action delays.
use super::{CombatStats, Plan, Rotation};
use crate::{spell, Cost, Op, Stats, Value};
use retail_combat::{trials::Stream, Actor, Error, Event, Kind, Ms, Output, Sink, Window};

#[derive(Clone, Copy)]
pub struct Weapon {
    pub speed_ms: Ms,
    pub average: f64,
}
#[derive(Clone, Copy)]
struct Hand {
    interval: Ms,
    damage: f64,
    gain: f64,
}

struct Part {
    delay: Ms,
    id: u32,
    base: f64,
}

pub struct RagePlan {
    common: Plan,
    hands: [Hand; 2],
    parts: [Part; 4],
    mastery: f64,
    cost: f64,
    initial: f64,
    gain: [f64; 2],
    swing_bonus: f64,
    ability_bonus: f64,
}

impl RagePlan {
    pub fn prepare(
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
    ) -> Result<Self, crate::Error> {
        if !ap.is_finite()
            || ap < 0.
            || weapons.iter().any(|w| {
                w.speed_ms < 1000 || w.speed_ms > 6000 || !w.average.is_finite() || w.average < 0.
            })
        {
            return Err(crate::Error::Stats);
        }
        let common = Plan::reckless_abandon(stats)?;
        let raw = super::super::raw;
        let mastery = spell(76856).unwrap().effects[2].sp * stats.mastery_points / 100.;
        let auto = 1. + raw(137050, 5) / 100.;
        let hands = std::array::from_fn(|i| {
            let hand = if i == 0 { 1. } else { 0.5 };
            let w = weapons[i];
            let seconds = w.speed_ms as f64 / 1000.;
            Hand {
                interval: (w.speed_ms as f64 / (1. + stats.haste)) as Ms,
                damage: (w.average + ap * seconds / 6.) * auto * common.direct_factor * hand,
                gain: (seconds * 1.75 * (1. + raw(137050, 6) / 100.) * hand * 10.).round() / 10.,
            }
        });
        let ramp = spell(184367).unwrap();
        let Cost::Fixed {
            amount: cost,
            kind: 1,
            ..
        } = ramp.cost
        else {
            unreachable!()
        };
        let parts = std::array::from_fn(|i| {
            let trigger = &ramp.effects[i + 1];
            let attack = spell(trigger.trigger).unwrap();
            let off = i % 2 == 0;
            let effective_ap = if off { stats.off_ap } else { stats.main_ap };
            let Value::Number(Op::Damage, amount) = attack
                .effects()
                .next()
                .unwrap()
                .evaluate(Stats {
                    effective_ap,
                    ..Stats::default()
                })
                .unwrap()
            else {
                unreachable!()
            };
            let aura = spell(137050)
                .unwrap()
                .effects()
                .find_map(|e| e.amount_factor(attack, false))
                .unwrap();
            Part {
                id: attack.id,
                delay: trigger.delay_ms.into(),
                base: amount * aura * common.direct_factor * if off { 0.5 } else { 1. },
            }
        });
        let gain = [23881, 85288].map(|id| {
            let e = &spell(id).unwrap().effects[1];
            assert_eq!(e.resource, "rage");
            e.value / e.divisor
        });
        Ok(Self {
            common,
            hands,
            parts,
            mastery,
            cost,
            gain,
            initial: raw(396749, 1) / spell(1719).unwrap().effects[2].divisor,
            swing_bonus: 1. + raw(1719, 1) / 100.,
            ability_bonus: 1. + raw(1719, 6) / 100.,
        })
    }

    pub fn start(&self, seed: u64, trial: u64) -> Fighter<'_> {
        let mut rng = Stream::new(seed, trial);
        let swings = [0, rng.delay(50, 25, 10, self.hands[1].interval / 2)];
        Fighter {
            plan: self,
            rotation: self.common.start(),
            swings,
            rng,
            rage: 0.,
            gained: 0.,
            rampages: 0,
            parts: [Ms::MAX; 4],
            queued: false,
        }
    }
}

pub struct Fighter<'a> {
    plan: &'a RagePlan,
    pub rotation: Rotation<'a>,
    rng: Stream,
    swings: [Ms; 2],
    parts: [Ms; 4],
    queued: bool,
    pub rage: f64,
    pub gained: f64,
    pub rampages: usize,
}

impl Fighter<'_> {
    fn gain(&mut self, amount: f64) {
        let actual = amount.min(100. - self.rage);
        self.gained += actual;
        self.rage += actual;
    }
}

impl Actor for Fighter<'_> {
    fn step<S: Sink>(
        &mut self,
        now: Ms,
        w: &Window<'_>,
        out: &mut Output<'_, S>,
    ) -> Result<Option<Ms>, Error> {
        let target = self.rotation.target(w)?;
        let p = self.plan;
        let active = self.rotation.enraged(now);
        let mut emit = |spell, amount| {
            out.emit(Event {
                source: 0,
                target,
                kind: Kind::Damage,
                spell,
                amount,
            })
        };
        for (i, h) in p.hands.iter().enumerate() {
            if self.swings[i] == now {
                self.swings[i] += h.interval;
                // A single white attack table has mutually exclusive crit and miss.
                if !self.rng.roll(0.19) {
                    let crit = (p.common.crit / 0.81).min(1.);
                    emit(0, h.damage * (1. + crit) * (1. + active * p.mastery))?;
                    let bonus = if now < self.rotation.reck_until {
                        p.swing_bonus
                    } else {
                        1.
                    };
                    self.gain(h.gain * bonus);
                }
            }
        }
        let ready = now >= self.rotation.gcd;
        if ready && !self.queued && now >= self.rotation.reck_ready {
            self.rotation.activate(now);
            self.gain(p.initial);
        }
        let empowered = now < self.rotation.reck_until;
        let mut strike = false;
        let mut rampage = false;
        if ready {
            let r = &mut self.rotation;
            let cast = r.bt.min(r.rb);
            if !self.queued && r.reck_ready > now && r.reck_ready <= now + 250 {
                r.gcd = r.reck_ready;
            } else if !self.queued && self.rage >= p.cost {
                self.rage -= p.cost;
                self.rampages += 1;
                rampage = true;
                for (i, part) in p.parts.iter().enumerate() {
                    self.parts[i] = now + part.delay;
                }
            } else if cast <= now {
                strike = true;
                self.queued = false;
            } else if cast <= now + 250 {
                self.queued = true;
                r.gcd = cast;
            } else {
                r.gcd = now + self.rng.delay(100, 10, 1, 300);
            }
        }
        let family = usize::from(now < self.rotation.bt);
        self.rotation.resolve(now, target, out, strike)?;
        if strike {
            self.gain(p.gain[family] * if empowered { p.ability_bonus } else { 1. });
        }
        if rampage {
            self.rotation.states.clear();
            self.rotation.states.push((now + p.common.enrage, 1.));
        }
        if strike || rampage {
            self.rotation.gcd = now + p.common.gcd + self.rng.delay(5, 1, 0, 50);
        }
        for (i, part) in p.parts.iter().enumerate() {
            if self.parts[i] == now {
                let crit = (p.common.crit
                    + if empowered {
                        p.common.abandon.as_ref().unwrap().bonus_crit
                    } else {
                        0.
                    })
                .min(1.);
                let amount =
                    part.base * (1. + crit) * (1. + p.mastery * self.rotation.enraged(now));
                out.emit(Event {
                    source: 0,
                    target,
                    kind: Kind::Damage,
                    spell: part.id,
                    amount,
                })?;
                self.parts[i] = Ms::MAX;
            }
        }
        let next = self
            .parts
            .iter()
            .chain(&self.swings)
            .copied()
            .fold(self.rotation.gcd, Ms::min);
        self.rotation.finish(now, w, next)
    }
}
