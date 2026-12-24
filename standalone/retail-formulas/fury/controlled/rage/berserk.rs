//! Rampaging Berserker in Live 18428cd. Only strength varies in the
//! weapon control. Weapon DPS and base weapon damage stay constant.
use super::{spell, CombatStats, Ms, Stream, Weapon};
use crate::{fury::Fury, Error};
use retail_combat::stacks::{StackRule, TimedStacks};

#[derive(Clone, Copy)]
pub(super) struct Scale {
    pub swings: [f64; 2],
    pub main: f64,
    pub off: f64,
}
impl Scale {
    pub const BASE: Self = Self {
        swings: [1.; 2],
        main: 1.,
        off: 1.,
    };
    pub fn strike(self, id: u32) -> f64 {
        match id {
            // Auto attacks are scaled separately. Storm Bolt snapshots on launch.
            0 | 107570 => 1.,
            85384 | 335100 | 163558 | 95738 | 385061 | 184707 | 201364 | 44949 | 199851 => self.off,
            _ => self.main,
        }
    }
}

struct StrengthCurve {
    ap: f64,
    stats: CombatStats,
    weapons: [Weapon; 2],
    power: f64,
    strength: f64,
    cap: u16,
}
impl StrengthCurve {
    fn table(&self, extra: f64) -> Vec<Scale> {
        let Self {
            ap,
            stats,
            weapons,
            power,
            strength,
            ..
        } = *self;
        (0..=self.cap)
            .map(|n| {
                // player_t::get_attribute floors after applying the stack
                // multiplier. Only the subsequent attack power step rounds.
                let delta = ((ap + extra) * (1. + strength * n as f64)).floor() - ap.floor();
                if power != 1. {
                    // Undo rounding of the integer hand AP before recomputing
                    // each stack. White swings scale weapon damage separately.
                    let hand =
                        |base: f64| (((base / power).round() + delta) * power).round() / base;
                    let white = (ap.floor() * power).round();
                    let gain = ((ap.floor() + delta) * power).round() - white;
                    return Scale {
                        main: hand(stats.main_ap),
                        off: hand(stats.off_ap),
                        swings: weapons.map(|w| {
                            1. + gain / (white + w.average * power * 6000. / w.speed_ms as f64)
                        }),
                    };
                }
                Scale {
                    main: 1. + delta / stats.main_ap,
                    off: 1. + delta / stats.off_ap,
                    swings: weapons
                        .map(|w| 1. + delta / (ap.floor() + w.average * 6000. / w.speed_ms as f64)),
                }
            })
            .collect()
    }
}

pub(super) struct Plan {
    curve: StrengthCurve,
    rule: StackRule,
    scales: Vec<Scale>,
    pub initial: u16,
    pub discount: f64,
    pub damage: [f64; 2],
}

impl Plan {
    // All tables are relative to the same unbuffed weapon amounts.
    pub fn with_strength(&self, extra: f64) -> Vec<Scale> {
        self.curve.table(extra)
    }

    pub fn prepare(
        build: &Fury,
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
        common: &mut super::Plan,
    ) -> Result<Option<Self>, Error> {
        let second = build.entry(137003).map_or(0, |t| t.rank());
        let last = build.entry(137002).is_some();
        if last && second != 2 || second > 0 && build.entry(137004).is_none() {
            return Err(Error::Entry);
        }
        let Some(first) = build.entry(137004) else {
            return Ok(None);
        };
        if ap <= 0. || stats.main_ap < ap || stats.off_ap < ap {
            return Err(Error::Stats);
        }
        let buff = spell(
            first
                .effects()
                .find(|e| e.effect.index == 2)
                .ok_or(Error::Entry)?
                .effect
                .trigger,
        )
        .ok_or(Error::Entry)?;
        let cap = buff.max_stacks.ok_or(Error::Entry)?;
        let rule =
            StackRule::new(cap, super::super::duration(buff.id)).map_err(|_| Error::Entry)?;
        let strength = buff.effects().next().ok_or(Error::Entry)?.raw() / 100.;
        let power = build.power_factor();
        let curve = StrengthCurve {
            ap,
            stats,
            weapons,
            power,
            strength,
            cap,
        };
        let scales = curve.table(0.);
        let base = crate::shared_modifier(&[184707, 184709, 201364, 201363], |s| {
            first.effects().find_map(|e| e.amount_factor(s, false))
        })?;
        let reck = common.abandon.as_mut().ok_or(Error::Entry)?;
        reck.duration = (reck.duration as f64 * (1. + build.raw(137002, 1) / 100.)) as Ms;
        Ok(Some(Self {
            rule,
            curve,
            scales,
            initial: build.raw(137002, 2) as u16,
            discount: build.raw(137003, 1) / 10.,
            damage: [base, base * (1. + build.raw(137003, 2) / 100.)],
        }))
    }
    pub fn start(&self) -> State {
        State {
            stacks: self.rule.start(),
        }
    }
}

pub(super) struct State {
    stacks: TimedStacks,
}
impl State {
    pub fn advance(&mut self, plan: &Plan, now: Ms) -> Result<Scale, retail_combat::Error> {
        Ok(plan.scales[self.stacks.advance(now)? as usize])
    }
    pub fn next(&self) -> Ms {
        self.stacks.next_event().unwrap_or(Ms::MAX)
    }
    pub fn applying(&self, now: Ms) -> bool {
        self.stacks.next_application() == Some(now)
    }
    pub fn count(&self) -> usize {
        self.stacks.active() as usize
    }
    pub fn active(&self) -> bool {
        self.stacks.active() > 0
    }
    // SimC combines triggers inside the same aura delay (Recklessness
    // followed by the first Rampage hit one millisecond later).
    pub fn trigger(
        &mut self,
        at: Ms,
        n: u16,
        rng: &mut Stream,
    ) -> Result<(), retail_combat::Error> {
        if n > 0 {
            let time = at + rng.delay(30, 5, 1, 100);
            for _ in 0..n {
                self.stacks.schedule(time)?;
            }
        }
        Ok(())
    }
}

#[test]
fn validate_progression_and_replay_opening() {
    let stats = CombatStats::probe();
    let prepare = |entries: &[(u32, u8)]| {
        let mut common = super::super::Plan::reckless_abandon(stats).unwrap();
        let build = Fury::new(entries).unwrap();
        let b = Plan::prepare(
            &build,
            stats,
            868.,
            [Weapon {
                speed_ms: 3600,
                average: 335.5,
            }; 2],
            &mut common,
        )?;
        Ok::<_, Error>((b.unwrap(), common.abandon.unwrap().duration))
    };
    for bad in [&[(137003, 1)][..], &[(137004, 1), (137003, 1), (137002, 1)]] {
        assert!(prepare(bad).is_err());
    }
    let (b, duration) = prepare(&[(137004, 1), (137003, 2), (137002, 1)]).unwrap();
    assert_eq!(duration, 18000);
    assert_eq!(b.discount, -30.);
    let mut state = b.start();
    let mut rng = Stream::new(1, 1);
    state.trigger(0, b.initial + 1, &mut rng).unwrap();
    let t = state.next();
    assert_eq!(state.advance(&b, 0).unwrap().main, 1.);
    let scale = state.advance(&b, t).unwrap();
    assert!((scale.main * 1427. - 1531.).abs() < 1e-8);
    assert!((scale.swings[1] * (335.5 + 868. * 0.6) - (335.5 + 972. * 0.6)).abs() < 1e-8);
    assert_eq!(state.advance(&b, t + 8000).unwrap().main, 1.);
}

#[test]
fn mixed_weapons_use_floored_strength_before_weapon_ap() {
    let stats = CombatStats {
        main_ap: 1439.,
        off_ap: 1494.,
        ..CombatStats::probe()
    };
    let mut common = super::super::Plan::reckless_abandon(stats).unwrap();
    let build = Fury::new(&[(137004, 1), (137003, 2), (137002, 1)]).unwrap();
    let plan = Plan::prepare(
        &build,
        stats,
        880.,
        [
            Weapon {
                speed_ms: 3600,
                average: 335.5,
            },
            Weapon {
                speed_ms: 3600,
                average: 368.5,
            },
        ],
        &mut common,
    )
    .unwrap()
    .unwrap();
    // SimC 18428cd direct amount trace with 249277 and 251117.
    for (n, expected) in [1439., 1465., 1491., 1518., 1544., 1570., 1597.]
        .into_iter()
        .enumerate()
    {
        assert!((plan.scales[n].main * 1439. - expected).abs() < 1e-8);
        assert!((plan.scales[n].off * 1494. - expected - 55.).abs() < 1e-8);
    }
}
