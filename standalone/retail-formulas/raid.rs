//! Shared timing for raid effects. Durations and magnitudes come from the
//! pinned spell catalog. Actors decide which clocks consume each effect.
use crate::{spell, Error, Lifetime};
use retail_combat::Ms;

#[derive(Clone, Copy, Default)]
pub struct Raid {
    pub bloodlust: Option<Bloodlust>,
    pub battle_shout: bool,
    pub mark_of_the_wild: bool,
    pub mystic_touch: bool,
    pub hunters_mark: bool,
    pub chaos_brand: bool,
    pub skyfury: Skyfury,
}

/// Flat additions are applied after rating conversion, including on re-proc.
#[derive(Clone, Copy, Default)]
pub struct Bonuses {
    pub(crate) attack_power: f64,
    pub(crate) versatility: f64,
    pub(crate) mastery_points: f64,
}

#[derive(Clone, Copy)]
pub(crate) struct Vulnerability {
    pub physical: f64,
    pub magic: f64,
}
impl Vulnerability {
    pub const NONE: Self = Self {
        physical: 1.,
        magic: 1.,
    };
}

impl Raid {
    pub const PASSIVES: Self = Self {
        bloodlust: None,
        battle_shout: true,
        mark_of_the_wild: true,
        mystic_touch: true,
        hunters_mark: true,
        chaos_brand: true,
        skyfury: Skyfury::Off,
    };

    pub(crate) fn prepare(self) -> Result<(Bonuses, Vulnerability), Error> {
        fn effect(id: u32, enabled: bool) -> Result<f64, Error> {
            if !enabled {
                return Ok(0.);
            }
            let value = spell(id)
                .and_then(|s| s.effects().find(|e| e.effect.index == 1))
                .ok_or(Error::Entry)?
                .raw();
            if !(0. < value && value <= 100.) {
                return Err(Error::Entry);
            }
            Ok(value / 100.)
        }
        let bonuses = Bonuses {
            attack_power: effect(6673, self.battle_shout)?,
            versatility: effect(1126, self.mark_of_the_wild)?,
            mastery_points: if matches!(self.skyfury, Skyfury::Full | Skyfury::MasteryOnly) {
                spell(462854)
                    .and_then(|s| s.effects().find(|e| e.effect.id == 1173055))
                    .ok_or(Error::Entry)?
                    .raw()
            } else {
                0.
            },
        };
        // Live 18428cd sim.cpp:4787, player.cpp:5907. The first active
        // target remains marked at every health percentage.
        let marked = 1. + effect(259556, self.hunters_mark)?;
        Ok((
            bonuses,
            Vulnerability {
                physical: marked * (1. + effect(113746, self.mystic_touch)?),
                magic: marked * (1. + effect(1490, self.chaos_brand)?),
            },
        ))
    }
}

#[test]
fn separate_player_bonuses_and_target_schools() {
    let (b, v) = Raid::PASSIVES.prepare().unwrap();
    assert_eq!((b.attack_power, b.versatility), (0.05, 0.03));
    assert_eq!(v.physical, 1.03 * 1.05);
    assert_eq!(v.magic, 1.03 * 1.03);
    let (b, v) = Raid::default().prepare().unwrap();
    assert_eq!((b.attack_power, b.versatility), (0., 0.));
    assert_eq!((v.physical, v.magic), (1., 1.));
}

#[derive(Clone, Copy)]
pub struct Bloodlust {
    start: Ms,
    end: Ms,
    pub(crate) factor: f64,
}

impl Bloodlust {
    /// An actual activation time, after any trigger conditions were resolved.
    pub fn at(start: Ms) -> Result<Self, Error> {
        let s = spell(2825).ok_or(Error::Entry)?;
        let Some(Lifetime::Finite(duration)) = s.timing.duration else {
            return Err(Error::Entry);
        };
        // 856 is A_HASTE_ALL. The other effect (857) changes visual scale.
        let haste = s
            .effects()
            .find(|e| e.effect.id == 856)
            .ok_or(Error::Entry)?
            .raw();
        if duration == 0 || !haste.is_finite() || haste <= 0. {
            return Err(Error::Entry);
        }
        let end = start
            .checked_add(duration)
            .filter(|v| *v < Ms::MAX)
            .ok_or(Error::Overflow)?;
        Ok(Self {
            start,
            end,
            factor: 1. + haste / 100.,
        })
    }

    pub fn active(self, now: Ms) -> bool {
        (self.start..self.end).contains(&now)
    }

    pub fn next_boundary(self, now: Ms) -> Option<Ms> {
        if now < self.start {
            Some(self.start)
        } else if now < self.end {
            Some(self.end)
        } else {
            None
        }
    }

    pub fn start(self) -> Ms {
        self.start
    }
}

#[test]
fn bloodlust_uses_only_haste_in_its_actual_window() {
    let b = Bloodlust::at(5_000).unwrap();
    assert_eq!(b.factor, 1.3);
    assert_eq!(b.next_boundary(0), Some(5_000));
    assert!(!b.active(4_999));
    assert!(b.active(5_000));
    assert_eq!(b.next_boundary(5_000), Some(45_000));
    assert!(b.active(44_999));
    assert!(!b.active(45_000));
    assert_eq!(b.next_boundary(45_000), None);
    assert!(Bloodlust::at(Ms::MAX - 39_999).is_err());
}

/// Single-component modes are diagnostic overrides for paired SimC replays.
#[derive(Clone, Copy, Default)]
pub enum Skyfury {
    #[default]
    Off,
    MasteryOnly,
    RepeatsOnly,
    Full,
}

#[derive(Clone, Copy)]
pub(crate) struct ExtraSwings {
    chance: f64,
    cooldown: Ms,
}

impl Skyfury {
    pub(crate) fn repeats(self) -> Result<Option<ExtraSwings>, Error> {
        if !matches!(self, Self::Full | Self::RepeatsOnly) {
            return Ok(None);
        }
        let s = spell(462854).ok_or(Error::Entry)?;
        let chance = f64::from(s.proc_percent.ok_or(Error::Entry)?) / 100.;
        let cooldown = s.timing.internal_ms.ok_or(Error::Entry)?;
        if !(0. < chance && chance <= 1.) || cooldown == 0 {
            return Err(Error::Entry);
        }
        Ok(Some(ExtraSwings { chance, cooldown }))
    }
}

pub struct SwingState {
    ready: Ms,
    rng: retail_combat::trials::Stream,
    pub procs: [u32; 2],
}

impl SwingState {
    pub(crate) fn new(seed: u64, trial: u64) -> Self {
        Self {
            ready: 0,
            rng: retail_combat::trials::Stream::new(seed ^ 462854, trial),
            procs: [0; 2],
        }
    }

    /// One shared ICD starts on success, never on a miss or a failed roll.
    pub(crate) fn trigger(&mut self, rule: ExtraSwings, now: Ms, hand: usize) -> bool {
        if now < self.ready || !self.rng.roll(rule.chance) {
            return false;
        }
        self.ready = now + rule.cooldown;
        self.procs[hand] += 1;
        true
    }
}

#[test]
fn shared_repeat_icd_does_not_consume_a_failed_roll() {
    let mut rule = Skyfury::Full.repeats().unwrap().unwrap();
    assert_eq!((rule.cooldown, rule.chance), (100, 0.2));
    assert!(Skyfury::MasteryOnly.repeats().unwrap().is_none());
    let mut state = SwingState::new(1, 1);
    rule.chance = 0.;
    assert!(!state.trigger(rule, 0, 0));
    rule.chance = 1.;
    assert!(state.trigger(rule, 1, 1));
    assert!(!state.trigger(rule, 1, 1));
    assert!(!state.trigger(rule, 100, 0));
    assert!(state.trigger(rule, 101, 0));
    assert_eq!(state.procs, [1, 1]);
}
