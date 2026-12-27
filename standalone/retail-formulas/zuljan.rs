//! Bite of Zul'jan, grouped melee targets. Projectiles snapshot at launch.
//! Each target has its own tick cadence and poison expirations.
use crate::ZULJAN as Z;
use retail_combat::{
    periodic::{Refresh, RefreshedTicks},
    rppm::RealPpm,
    trials::Stream,
    Error, Ms, Unit,
};
use std::collections::VecDeque;

pub struct Rule {
    pub level: u32,
    pub venom_rate: f64,
    pub guillotine_rate: f64,
    pub chain: usize,
    pub chain_factor: f64,
    pub burst_radius: usize,
    pub tick: f64,
    pub burst: f64,
    pub hit: f64,
    pub missing: f64,
    pub bonus: f64,
    pub travel: Ms,
    pub period: Ms,
    pub duration: Ms,
    pub cap: usize,
}

#[derive(Clone, Copy)]
pub struct Damage {
    pub tick: f64,
    pub burst: f64,
    pub hit: f64,
}

impl Damage {
    fn level(level: u32) -> Result<Self, crate::Error> {
        crate::ZULJAN_LEVELS
            .iter()
            .find(|r| r.0 == level)
            .map(|r| r.1)
            .ok_or(crate::Error::Entry)
    }
    const DEFAULT: Self = Self {
        tick: Z.tick,
        burst: Z.burst,
        hit: Z.hit,
    };
}

#[derive(Clone, Copy)]
pub struct Equipped {
    gear: Loadout,
    damage: Damage,
}

impl Equipped {
    pub fn prepare(
        weapon: Option<u32>,
        accessory: Option<u32>,
        mitigation: f64,
        versatility: f64,
    ) -> Result<Self, crate::Error> {
        let gear = Loadout {
            weapon: weapon.is_some(),
            accessory: accessory.is_some(),
            mitigation,
            versatility,
        };
        let poison = Damage::level(weapon.unwrap_or(Z.level))?;
        let blade = Damage::level(accessory.unwrap_or(Z.level))?;
        Ok(Self {
            gear,
            damage: Damage {
                hit: blade.hit,
                ..poison
            },
        })
    }
    pub fn start(self, seed: u64, trial: u64) -> State {
        self.gear.start_scaled(seed, trial, self.damage)
    }
}

#[derive(Clone, Copy)]
pub struct Loadout {
    pub weapon: bool,
    pub accessory: bool,
    pub mitigation: f64,
    pub versatility: f64,
}
impl Loadout {
    pub fn start(self, seed: u64, trial: u64) -> State {
        self.start_scaled(seed, trial, Damage::DEFAULT)
    }
    fn start_scaled(self, seed: u64, trial: u64, damage: Damage) -> State {
        State {
            gear: self,
            damage,
            venom: Driver::new(seed, trial, 1291718),
            blade: Guillotine::new(seed, trial),
            shots: Default::default(),
            primary: Poison::new(),
            secondary: Vec::new(),
            counts: [0; 3],
        }
    }
}
struct Driver {
    timer: RealPpm,
    rng: Stream,
}
impl Driver {
    fn new(seed: u64, trial: u64, id: u64) -> Self {
        Self {
            timer: Default::default(),
            rng: Stream::new(seed ^ id, trial),
        }
    }
    fn roll(&mut self, now: Ms, rate: f64) -> Result<bool, Error> {
        self.timer.attempt(now, rate, 0, true, |p| self.rng.roll(p))
    }
}
/// Driver and launch damage shared by melee and ranged owners.
pub(crate) struct Guillotine(Driver);
impl Guillotine {
    pub fn new(seed: u64, trial: u64) -> Self {
        Self(Driver::new(seed, trial, 1291728))
    }
    pub fn roll(&mut self, now: Ms, haste: f64) -> Result<bool, Error> {
        self.0.roll(now, Z.guillotine_rate * haste)
    }
    pub fn missing_health(hp: f64) -> f64 {
        1. + Z.missing * (100. - hp)
    }
}

pub struct State {
    gear: Loadout,
    damage: Damage,
    venom: Driver,
    blade: Guillotine,
    shots: VecDeque<(Ms, f64, Option<Unit>)>,
    primary: Poison,
    secondary: Vec<(Unit, Poison)>,
    pub counts: [u32; 3],
}
struct Poison {
    expires: VecDeque<Ms>,
    dot: RefreshedTicks,
}
impl Poison {
    fn new() -> Self {
        Self {
            expires: Default::default(),
            dot: RefreshedTicks::new(Refresh::Pandemic, Z.period, Z.duration)
                .expect("checked spell data"),
        }
    }
    fn next(&self) -> Ms {
        self.expires
            .front()
            .copied()
            .unwrap_or(Ms::MAX)
            .min(self.dot.next_tick().unwrap_or(Ms::MAX))
    }
    fn apply(&mut self, now: Ms) -> Result<(), Error> {
        self.dot.apply(now)?;
        if self.expires.len() < Z.cap {
            self.expires.push_back(now + Z.duration + 1);
        }
        Ok(())
    }
    fn resolve(
        &mut self,
        now: Ms,
        unit: Unit,
        targets: &[Unit],
        factor: f64,
        damage: Damage,
        emit: &mut impl FnMut(Unit, u32, f64) -> Result<(), Error>,
    ) -> Result<u32, Error> {
        let mut bursts = 0;
        while self.expires.front() == Some(&now) {
            self.expires.pop_front();
            bursts += 1;
            // Each expiration splashes around its own victim. This probe
            // assumes a tightly stacked pack within the recorded radius.
            let scale = targets.len().min(20) as f64 / targets.len() as f64;
            for &id in targets {
                emit(id, 1306639, damage.burst * factor * scale)?;
            }
        }
        if let Some(weight) = self.dot.consume(now)? {
            if !self.expires.is_empty() {
                emit(
                    unit,
                    1306635,
                    damage.tick * factor * weight * self.expires.len() as f64,
                )?;
            }
        }
        Ok(bursts)
    }
}
impl State {
    pub fn next(&self) -> Ms {
        let first = self
            .shots
            .front()
            .map_or(Ms::MAX, |s| s.0)
            .min(self.primary.next());
        self.secondary
            .iter()
            .fold(first, |t, (_, poison)| t.min(poison.next()))
    }
    fn poison(&mut self, now: Ms) -> Result<(), Error> {
        self.counts[1] += 1;
        self.primary.apply(now)
    }
    pub fn resolve(
        &mut self,
        now: Ms,
        mul: f64,
        mut emit: impl FnMut(u32, f64) -> Result<(), Error>,
    ) -> Result<bool, Error> {
        self.resolve_pack(now, mul, &[1], |_, id, amount| emit(id, amount))
    }
    pub fn resolve_pack(
        &mut self,
        now: Ms,
        mul: f64,
        targets: &[Unit],
        mut emit: impl FnMut(Unit, u32, f64) -> Result<(), Error>,
    ) -> Result<bool, Error> {
        let &main = targets.first().ok_or(Error::InvalidTarget)?;
        let factor = self.gear.versatility * mul;
        let mut bursts =
            self.primary
                .resolve(now, main, targets, factor, self.damage, &mut emit)?;
        self.secondary.retain(|(id, _)| targets.contains(id));
        for (id, poison) in &mut self.secondary {
            bursts += poison.resolve(now, *id, targets, factor, self.damage, &mut emit)?;
        }
        self.counts[2] += bursts;
        let mut hit = bursts > 0;
        while self.shots.front().is_some_and(|s| s.0 == now) {
            let (_, amount, other) = self.shots.pop_front().unwrap();
            emit(
                main,
                if self.gear.weapon { 1306624 } else { 1306604 },
                amount,
            )?;
            if self.gear.weapon {
                self.poison(now)?;
                if let Some(id) = other.filter(|id| targets.contains(id)) {
                    emit(id, 1306624, amount * Z.chain_factor)?;
                    self.counts[1] += 1;
                    if let Some((_, poison)) =
                        self.secondary.iter_mut().find(|(target, _)| *target == id)
                    {
                        poison.apply(now)?;
                    } else {
                        let mut poison = Poison::new();
                        poison.apply(now)?;
                        self.secondary.push((id, poison));
                    }
                }
            }
            hit = true;
        }
        Ok(hit)
    }
    pub fn attack(&mut self, now: Ms, haste: f64, hp: f64, mul: f64) -> Result<(), Error> {
        self.attack_pack(now, haste, hp, mul, &[1])
    }
    pub fn attack_pack(
        &mut self,
        now: Ms,
        haste: f64,
        hp: f64,
        mul: f64,
        targets: &[Unit],
    ) -> Result<(), Error> {
        if self.gear.weapon && self.venom.roll(now, Z.venom_rate * haste)? {
            self.poison(now)?;
        }
        if self.gear.accessory && self.blade.roll(now, haste)? {
            self.counts[0] += 1;
            let damage = self.damage.hit
                * self.gear.mitigation
                * self.gear.versatility
                * mul
                * Guillotine::missing_health(hp)
                * if self.gear.weapon { Z.bonus } else { 1. };
            let other = if self.gear.weapon && Z.chain == 2 {
                targets.get(1).copied()
            } else {
                None
            };
            self.shots.push_back((now + Z.travel, damage, other));
        }
        Ok(())
    }
}
#[test]
fn staggered_applications_keep_tick_phase_and_burst_independently() {
    let mut s = Loadout {
        weapon: true,
        accessory: true,
        mitigation: 0.7,
        versatility: 1.,
    }
    .start(1, 1);
    s.shots.push_back((1300, 123., None));
    let mut events = vec![];
    for t in [1300, 2300, 3300, 4300, 5300, 6300, 6358, 7300, 7301] {
        s.resolve(t, 1., |id, d| {
            events.push((id, d));
            Ok(())
        })
        .unwrap();
        if t == 6358 {
            s.poison(t).unwrap();
        }
    }
    assert_eq!(events[0], (1306624, 123.));
    assert_eq!(events[6], (1306635, Z.tick * 2.));
    assert_eq!(events[7], (1306639, Z.burst));
    assert_eq!(s.next(), 8300);
}

#[test]
fn perfected_chain_applies_independent_poison_and_each_expiry_hits_the_pack() {
    let mut state = Loadout {
        weapon: true,
        accessory: true,
        mitigation: 0.7,
        versatility: 1.,
    }
    .start(1, 1);
    assert_eq!((Z.chain, Z.burst_radius), (2, 8));
    state.shots.push_back((1000, 123., Some(2)));
    let mut hits = Vec::new();
    for now in [1000, 2000, 3000, 4000, 5000, 6000, 7000, 7001] {
        state
            .resolve_pack(now, 1., &[1, 2, 3], |id, spell, amount| {
                hits.push((id, spell, amount));
                Ok(())
            })
            .unwrap();
    }
    assert_eq!(hits[..2], [(1, 1306624, 123.), (2, 1306624, 123.)]);
    for target in 1..=3 {
        assert_eq!(
            hits.iter()
                .filter(|(id, spell, _)| *id == target && *spell == 1306635)
                .count(),
            if target == 3 { 0 } else { 6 }
        );
        assert_eq!(
            hits.iter()
                .filter(|(id, spell, _)| *id == target && *spell == 1306639)
                .count(),
            2
        );
    }
    assert_eq!(state.counts, [0, 2, 2]);
}

#[test]
fn a_new_enemy_cannot_inherit_an_in_flight_chain() {
    let mut state = Loadout {
        weapon: true,
        accessory: true,
        mitigation: 0.7,
        versatility: 1.,
    }
    .start(1, 1);
    state.shots.push_back((1000, 123., Some(2)));
    state
        .resolve_pack(1000, 1., &[1, 3], |target, _, _| {
            assert_eq!(target, 1);
            Ok(())
        })
        .unwrap();
    assert!(state.secondary.is_empty());
    assert_eq!(state.counts[1], 1);
}

#[test]
fn weapon_and_accessory_budgets_are_independent() {
    let pair = Equipped::prepare(Some(334), Some(318), 0.7, 1.)
        .unwrap()
        .start(1, 1);
    assert_eq!(
        (pair.damage.tick, pair.damage.burst, pair.damage.hit),
        (874.4694, 2295.043, 35093.84)
    );
    let single = Equipped::prepare(None, Some(318), 0.7, 1.)
        .unwrap()
        .start(1, 1);
    assert!(!single.gear.weapon && single.gear.accessory);
    assert_eq!(single.damage.hit, pair.damage.hit);
    assert!(Equipped::prepare(Some(335), Some(318), 0.7, 1.).is_err());
    assert!(Equipped::prepare(None, Some(319), 0.7, 1.).is_err());
}
