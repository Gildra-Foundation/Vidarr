//! MID2 ranged trinkets. Guillotine rolls on attack launch and the Heart
//! rolls on landed attacks. Each projectile snapshots its own crit chance.
use super::*;
use crate::{trinkets::Ulatek, zuljan::Guillotine, ULATEK, ZULJAN};
use std::collections::VecDeque;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord)]
pub enum Accessories {
    #[default]
    None,
    Guillotine,
    Both,
}

pub(super) struct Factors {
    kind: Accessories,
    pub ap: Box<[f64]>,
}
impl Factors {
    pub fn new(kind: Accessories, agi: f64, multiplier: f64, weapon: f64) -> Option<Self> {
        if kind == Accessories::None {
            return None;
        }
        let ap = if kind == Accessories::Both {
            let base = (agi * multiplier).floor() + weapon;
            (0..=ULATEK.cap)
                .map(|n| (((agi + ULATEK.strength(n)) * multiplier).floor() + weapon) / base)
                .collect()
        } else {
            Box::default()
        };
        Some(Self { kind, ap })
    }
}

#[derive(Clone, Copy)]
struct Missile {
    raw: f64,
    chance: f64,
}
impl Missile {
    fn damage(self, bonus: f64) -> f64 {
        self.raw * 0.70 * (1. + self.chance.min(1.) * bonus)
    }
}

pub(super) struct State {
    blade: Guillotine,
    shots: VecDeque<(Ms, Missile)>,
    casts: u32,
    heart: Option<Ulatek<Missile>>,
}

impl State {
    pub fn new(plan: &Plan, seed: u64, trial: u64) -> Option<Self> {
        let kind = plan.accessories.as_ref()?.kind;
        Some(Self {
            blade: Guillotine::new(seed, trial),
            shots: VecDeque::new(),
            casts: 0,
            heart: (kind == Accessories::Both).then(|| Ulatek::new(seed, trial)),
        })
    }
    pub fn next(&self) -> Option<Ms> {
        self.shots
            .front()
            .map(|x| x.0)
            .into_iter()
            .chain(
                self.heart
                    .as_ref()
                    .map(Ulatek::next)
                    .filter(|&t| t != Ms::MAX),
            )
            .min()
    }
    pub fn account(&mut self, from: Ms, now: Ms) {
        if let Some(h) = &mut self.heart {
            h.account(from, now)
        }
    }
    pub fn activate(&mut self, now: Ms) {
        if let Some(h) = &mut self.heart {
            h.activate(now)
        }
    }
    pub fn stacks(&self, now: Ms) -> Option<usize> {
        self.heart.as_ref()?.active(now)
    }
}
impl Marks<'_> {
    pub fn accessory_counts(&self, end: Ms) -> (u32, u32, Ms, Ms) {
        let Some(a) = &self.accessories else {
            return (0, 0, 0, 0);
        };
        let Some(h) = &a.heart else {
            return (a.casts, 0, 0, 0);
        };
        let mut uptime = h.uptime;
        let mut stacked = h.stacking;
        if let Some(n) = h.active(self.updated) {
            let span = h
                .remaining(self.updated)
                .min(end.saturating_sub(self.updated));
            uptime += span;
            if n > 0 {
                stacked += span
            }
        }
        (a.casts, h.procs, uptime, stacked)
    }

    pub(super) fn accessory_events<S: Sink>(
        &mut self,
        now: Ms,
        w: &Window<'_>,
        launched: bool,
        mut landed: bool,
        out: &mut Output<'_, S>,
    ) -> Result<(), Error> {
        let Some(a) = &mut self.accessories else {
            return Ok(());
        };
        let p = self.plan;
        let t = p.trueshot.as_ref().ok_or(Error::Unavailable)?;
        let r = p.runes.as_ref().ok_or(Error::Unavailable)?;
        let (chance, bonus) = t.item_crit[usize::from(self.ts_end.is_some())];
        let mut emit = |spell, shot: Missile| {
            out.emit(Event {
                source: self.source,
                target: w.phase.enemies[0],
                kind: Kind::Damage,
                spell,
                amount: shot.damage(bonus),
            })
        };
        while a.shots.front().is_some_and(|x| x.0 == now) {
            let (_, shot) = a.shots.pop_front().unwrap();
            emit(1306604, shot)?;
            landed = true;
        }
        if launched && a.blade.roll(now, p.haste)? {
            let raw = ZULJAN.hit * r.vers * Guillotine::missing_health(w.linear_boss_percent(now));
            a.shots.push_back((
                now.checked_add(ZULJAN.travel).ok_or(Error::Duration)?,
                Missile { raw, chance },
            ));
            a.casts += 1;
        }
        if let Some(h) = &mut a.heart {
            if let Some(shot) = h.resolve(now) {
                emit(1305374, shot)?;
            }
            if landed {
                h.attempt(
                    now,
                    p.haste,
                    Missile {
                        raw: ULATEK.damage * r.vers,
                        chance,
                    },
                    p.yards,
                )?;
            }
        }
        Ok(())
    }
}

#[test]
fn heart_adds_primary_before_mail_and_class_multipliers() {
    let factor = |kind| Factors::new(kind, 2533., 1.03 * 1.05, 934.);
    assert!(factor(Accessories::None).is_none());
    assert!(factor(Accessories::Guillotine).unwrap().ap.is_empty());
    let both = factor(Accessories::Both).unwrap();
    assert_eq!(both.ap.len(), ULATEK.cap + 1);
    for (n, extra) in [(0, 479.), (1, 532.), (3, 640.)] {
        let expected = (((2533_f64 + extra) * 1.03 * 1.05).floor() + 934.)
            / ((2533_f64 * 1.03 * 1.05).floor() + 934.);
        assert_eq!(both.ap[n], expected);
    }
}

#[test]
fn missile_keeps_launch_chance_and_uses_impact_bonus() {
    let missile = Missile {
        raw: 100.,
        chance: 0.5,
    };
    assert_eq!(missile.damage(1.), 105.);
    assert_eq!(missile.damage(2.), 140.);
}
