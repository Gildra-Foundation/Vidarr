//! Nonuniform decision intervals. Marginalize immediate damage and
//! contract only the joint successors carrying feedback. Exact and
//! conditional evaluation share the entire transition function.
mod auras;
mod dots;
mod impact;
mod poll;
pub use poll::SlayerPoll;
mod queue;
mod racial;
mod step;
mod timing;
mod thunder;
use super::super::{weights, Health, Horizon, State, Ticket};
use super::{Action, Candidate, Error, Failure, Reward, Slayer, Storm, Terms};
use crate::{
    fury::{
        auto_attacks::{
            wild::{Edge as WhiteEdge, Impact as White, Law as WhiteLaw},
            Active,
        },
        haste::{self, Speed, Trigger},
        rage::Rage,
        rotation::{storm::Phases, Model},
        sudden_death::{Dynamic, SuddenDeath},
    },
    markov::{self, sample::Stream},
};
use std::{collections::BTreeMap, sync::Arc};
pub use timing::SlayerTiming;

pub(in crate::fury::rotation::hybrid::horizon) struct Law {
    pub off_us: u64,
    pub timing: SlayerTiming,
    recharge: u64,
    charge: Rage,
    avatar_white: f64,
    avatar_duration: u32,
    power_duration: u32,
    thunder: thunder::Rules,
    auras: auras::Rules,
    speed: haste::Rules,
    racial: crate::fury::racial::RacialAction,
    layout: impact::Layout,
    sd: Option<SuddenDeath>,
    rates: Vec<Speed>,
    haste_slot: Option<bool>,
    periods: [f64; 2],
    damage: Damage,
    boost: Vec<Projection>,
}

// One active outcome for every consumer of this state's operands.
struct Projection {
    phases: Vec<Arc<Storm>>,
    slayer: Option<Slayer>,
    damage: Damage,
}

struct Damage {
    // [Berserk × Recklessness × Avatar][health]. Immutable tables stay
    // shared, including the aliased columns of builds without Avatar.
    snapshots: Vec<[Arc<Model>; 4]>,
    // Per strength, Recklessness, Enrage, ready/locked ICD and hand mask.
    white_modes: usize,
    white: Vec<[WhiteLaw; 3]>,
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Default)]
struct Point {
    elapsed: u64,
    s: State,
    reck: u64,
    cooldown: u64,
    cold: u64,
    // Both Burst charges share a fixed expiry, independent of haste.
    power_left: u32,
    thunder: thunder::Time,
    tail: u64,
    brutal: u32,
    fierce: u32,
    queued: Option<Action>,
    last_charge: bool,
    frenzy_pending: u64,
    hands: [u64; 2],
    // Older assignment wins a tied deadline (event_manager.cpp:145).
    off_first: bool,
    speed: haste::Timers,
    racial: racial::Timer,
    auras: auras::Timers,
    sd: Dynamic,
    dots: dots::Dots,
    spin: Spin,
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Default)]
struct Spin {
    cd: u64,
    bolt: u64,
    remaining: u64,
    tick: u64,
    odd: bool,
    target: u8,
    target_left: u64,
    demise: u8,
    demise_left: u64,
}

struct View<'a> {
    h: &'a Horizon,
    law: &'a Law,
    slayer: Option<&'a Slayer>,
    hp: Health,
    brutal_window: u32,
    alternative: Option<&'a Horizon>,
    fierce: super::DirectBuff,
}

#[derive(Clone, Copy)]
enum Direct {
    White,
    Rampage,
    Blow,
    Blood,
    Execute,
    Whirlwind,
}

impl Reward {
    #[inline]
    fn gain(&mut self, x: &mut Point, m: &Model, spend: Rage, gain: Rage) -> Result<(), Failure> {
        let _lost = x.gain(m, spend, gain)?;
        #[cfg(feature = "slayer-audit")]
        {
            self.audit.raw_rage += gain.points();
            self.audit.wasted_rage += _lost.points();
        }
        Ok(())
    }

    #[inline]
    fn rampage_hit(&mut self, x: &Point, amount: f64) {
        self.hit(Direct::Rampage, amount);
        if x.brutal != 0 {
            self.brutal += amount;
        }
    }

    #[inline]
    fn hit(&mut self, source: Direct, amount: f64) {
        self.hit_both(source, amount, amount);
    }

    #[inline]
    fn hit_both(&mut self, _source: Direct, amount: f64, other: f64) {
        self.damage += amount;
        self.alternative.damage += other;
        #[cfg(feature = "slayer-audit")]
        {
            match _source {
                Direct::Blow => self.alternative.blow += other,
                Direct::Blood => self.alternative.blood += other,
                _ => (),
            }
            let a = &mut self.audit;
            let part = match _source {
                Direct::White => &mut a.white,
                Direct::Rampage => &mut a.rampage,
                Direct::Blow => {
                    a.blow_casts += 1.;
                    &mut a.blow
                }
                Direct::Blood => {
                    a.blood_casts += 1.;
                    &mut a.blood
                }
                Direct::Execute => &mut a.execute,
                Direct::Whirlwind => &mut a.whirlwind,
            };
            *part += amount;
        }
    }
}

impl Law {
    pub fn configure(&mut self, timing: SlayerTiming) -> Result<(), Error> {
        self.auras
            .delays(timing.berserk_ms, timing.executioner_ms)?;
        self.timing = timing;
        Ok(())
    }

    pub fn new(
        c: &Candidate<'_>,
        phases: &[Arc<Storm>],
        map: [usize; 4],
        off_us: u64,
        charge: Rage,
        powered: Vec<Vec<Arc<Storm>>>,
        is_slayer: bool,
    ) -> Result<Self, Failure> {
        let phase = &phases[0];
        let b = c.build;
        let racial = crate::fury::racial::RacialAction::for_race(c.race);
        let base = b.precombat(c.race, c.items, c.full_plate)?;
        let stance = b.entry(112182).is_some();
        let auras = auras::Rules::new(b)?;
        let speed = b.haste_rules()?;
        // Four independent switches and one additive stack count. A missing
        // talent can never set its switch, so its two rows are identical.
        // Only one outcome can change haste. Avoid duplicate speed
        // tables for crit, mastery, versatility and pure strength grants.
        use crate::fury::racial::RacialAction;
        let mut fast = None;
        let mut haste_slot = None;
        if racial == RacialAction::AncestralCall
            || (racial == RacialAction::Berserking && phase.phases.cast().is_some())
        {
            for slot in 1..=racial.outcomes() {
                let active = b.precombat_effect(c.race, c.items, c.full_plate, 0, slot)?;
                if active.0.attack_haste != base.attack_haste {
                    if fast.replace(active).is_some() {
                        return Err(Error::Entry.into());
                    }
                    haste_slot = Some(slot == 2);
                }
            }
        }
        let mut rates = Vec::with_capacity(
            16 * (1 + usize::from(speed.frenzy_max)) * (1 + usize::from(fast.is_some())),
        );
        for stats in std::iter::once(&base).chain(fast.as_ref().map(|(s, _)| s)) {
            for frenzy in 0..=speed.frenzy_max {
                for mask in 0..16 {
                    let active = Active {
                        enraged: mask & 1 != 0,
                        berserker_stance: stance,
                        wild_strikes: mask & 2 != 0 && speed.wild_ms != 0,
                        ..Default::default()
                    };
                    let buffs = haste::Buffs {
                        frenzy,
                        violent_euphoria: mask & 4 != 0 && speed.euphoria_ms != 0,
                        surge_of_adrenaline: mask & 8 != 0 && speed.surge_ms != 0,
                    };
                    rates.push(speed.speed(stats, active, buffs)?);
                }
            }
        }
        let levels = phase.stacks.as_ref().map_or(0, |t| t.clock.levels());
        if auras.levels() > levels {
            return Err(Error::Entry.into());
        }
        if phases
            .iter()
            .any(|p| p.stacks.as_ref().map_or(0, |t| t.clock.levels()) != levels)
        {
            return Err(Error::Entry.into());
        }
        let compile = |phases: &[Arc<Storm>], slot: usize| -> Result<Damage, Failure> {
            let mut snapshots = Vec::with_capacity(4 * (1 + usize::from(levels)));
            // The snapshot array aliases a missing buff. The white table
            // stores only reachable rows, so its physical stride can differ.
            let white_modes = 1 + usize::from(phase.phases.cast().is_some());
            let mut white = Vec::with_capacity(4 * white_modes * (1 + usize::from(levels)));
            for level in 0..=levels {
                let (stats, _) = b.precombat_effect(c.race, c.items, c.full_plate, level, slot)?;
                for recklessness in [false, true] {
                    for avatar in [false, true] {
                        snapshots.push(map.map(|slot| {
                            let t = &phases[slot];
                            let modes = t
                                .stacks
                                .as_ref()
                                .map_or(&t.phases, |s| s.level(&t.phases, level));
                            Arc::clone(modes.shared_snapshot(recklessness, avatar))
                        }));
                    }
                    if recklessness && phase.phases.cast().is_none() {
                        break;
                    }
                    for enraged in [false, true] {
                        let pair = b.auto_attacks(
                            c.race,
                            &stats,
                            c.weapons,
                            Active {
                                berserker_stance: stance,
                                recklessness,
                                enraged,
                                ..Default::default()
                            },
                        )?;
                        for ready in [false, true] {
                            white.push([
                                pair.wild(White::Main, ready)?,
                                pair.wild(White::Off, ready)?,
                                pair.wild(White::Both, ready)?,
                            ]);
                        }
                    }
                }
            }
            Ok(Damage {
                snapshots,
                white,
                white_modes,
            })
        };
        let damage = compile(phases, 0)?;
        if powered.len() != racial.damage_tables() {
            return Err(Error::Entry.into());
        }
        let mut boost = Vec::with_capacity(powered.len());
        for (index, tables) in powered.into_iter().enumerate() {
            let slot = index + 1;
            if tables.len() != phases.len() {
                return Err(Error::Entry.into());
            }
            boost.push(Projection {
                damage: compile(&tables, slot)?,
                slayer: is_slayer
                    .then(|| {
                        Slayer::new(
                            c,
                            &tables[0],
                            crate::fury::rotation::TableMode::Effect(slot),
                        )
                    })
                    .transpose()?,
                phases: tables,
            });
        }
        let m = &phase.phases.up;
        Ok(Self {
            timing: SlayerTiming::default(),
            recharge: m.strikes.recharge,
            avatar_white: if m.avatar {
                b.white_avatar_factor()?
            } else {
                1.
            },
            avatar_duration: if m.avatar && b.entry(117402).is_some() {
                (3000 * b.storm_duration_ms()?) as u32
            } else {
                0
            },
            thunder: thunder::Rules::new(b, &phase.phases)?,
            power_duration: u32::try_from(
                m.power
                    .map_or(0, |p| p.duration_ms)
                    .checked_mul(3000)
                    .ok_or(Error::Overflow)?,
            )
            .map_err(|_| Error::Overflow)?,
            rates,
            haste_slot,
            racial,
            damage,
            boost,
            auras,
            layout: impact::Layout::new(m.rampage_delay, m.ww_delay)?,
            speed,
            periods: c.weapons.map(|w| (w.speed * 1000.).round()),
            sd: b
                .entry(112301)
                .map(|_| b.sudden_death_with_haste(1., 1.))
                .transpose()?,
            off_us,
            charge,
        })
    }

    fn view<'a>(&'a self, h: &'a Horizon, hp: Health) -> Result<View<'a>, Failure> {
        let slayer = h.slayer.as_ref();
        Ok(View {
            h,
            law: self,
            slayer,
            brutal_window: slayer.map_or(0, |s| s.brutal.thirds),
            alternative: None,
            fierce: slayer.map(|s| s.fierce).unwrap_or_default(),
            hp,
        })
    }

    pub fn sample(
        &self,
        h: &Horizon,
        hp: Health,
        rng: &mut Stream,
        brutal_window: u32,
        alternative: Option<&Horizon>,
    ) -> Result<Reward, Failure> {
        let mut view = self.view(h, hp)?;
        // A shared draw can represent a Cyclone user and a Brutal user.
        view.brutal_window = brutal_window;
        view.alternative = alternative;
        if let Some(other) = alternative {
            if other.fierce() {
                view.fierce = other.slayer.as_ref().ok_or(Error::Entry)?.fierce;
            }
        }
        let mut draw = Some(Ticket(rng.uniform()));
        let mut x = Point::default();
        let mut r = view.initial(self.off_us);
        view.open(self.off_us, &mut draw, &mut r, |p, _| x = p)?;
        r.alternative.damage = r.damage;
        view.accumulate(x, r, rng)
    }

    pub fn exact(
        &self,
        h: &Horizon,
        hp: Health,
        off_us: u64,
        limit: usize,
    ) -> Result<(Reward, usize), Failure> {
        let view = self.view(h, hp)?;
        let mut frontier = BTreeMap::new();
        let mut sum = view.initial(off_us);
        view.open(off_us, &mut None, &mut sum, |x, p| {
            *frontier.entry(x).or_insert(0.) += p
        })?;
        let mut work = 0;
        let mut mass = 0.;
        while let Some((x, p)) = frontier.pop_first() {
            if work >= limit {
                return Err(markov::Error::TooManyStates.into());
            }
            work += 1;
            view.row(x, &mut None, |y, q, amount| {
                if y.elapsed <= x.elapsed || y.elapsed > hp.length() {
                    return Err(markov::Error::InvalidLaw.into());
                }
                sum.add(&amount, p * q);
                if y.elapsed == hp.length() {
                    mass += p * q;
                } else {
                    *frontier.entry(y).or_insert(0.) += p * q;
                    if frontier.len() > limit - work {
                        return Err(markov::Error::TooManyStates.into());
                    }
                }
                Ok(())
            })?;
        }
        if (mass - 1.).abs() > 1e-8 {
            return Err(markov::Error::InvalidLaw.into());
        }
        Ok((sum, work))
    }

    #[inline]
    fn fast_remaining(&self, x: &Point) -> u64 {
        if self.haste_slot == Some(x.racial.second) {
            x.racial.live(self.racial)
        } else {
            0
        }
    }

    #[inline]
    fn speed(&self, x: &Point) -> Speed {
        let buffs = x.speed.buffs();
        let mask = usize::from(x.s.enrage > 0)
            | usize::from(x.speed.active(Active::default()).wild_strikes) << 1
            | usize::from(buffs.violent_euphoria) << 2
            | usize::from(buffs.surge_of_adrenaline) << 3;
        let active = self.fast_remaining(x) != 0;
        let level = usize::from(buffs.frenzy)
            + usize::from(active) * (1 + usize::from(self.speed.frenzy_max));
        self.rates[level * 16 + mask]
    }

    fn rescale(&self, x: &mut Point, old: Speed) -> Result<(), Failure> {
        let new = self.speed(x);
        if old.swing_time == new.swing_time && old.attack_haste == new.attack_haste {
            return Ok(());
        }
        let before = x.hands;
        self.timing.rescale(x, old, new, self.recharge)?;
        // player.cpp:14485–14500 reschedules the main hand first.
        // An unchanged off hand retains its older assignment.
        x.off_first = self.timing.whole_ms
            && x.hands[0] == x.hands[1]
            && before[1] == x.hands[1]
            && (x.off_first || before[0] != x.hands[0]);
        Ok(())
    }

    pub fn projection_count(&self) -> usize {
        self.boost.len()
    }

    pub fn power_phases(&self) -> impl Iterator<Item = &Arc<Storm>> {
        self.boost.iter().flat_map(|b| &b.phases)
    }

    #[inline]
    fn active_power(&self, x: &Point) -> Option<&Projection> {
        self.boost
            .get(usize::from(x.racial.second))
            .filter(|_| x.racial.live(self.racial) > 0)
    }

    #[inline]
    fn damage(&self, x: &Point) -> &Damage {
        self.active_power(x).map_or(&self.damage, |b| &b.damage)
    }

    fn white(&self, x: &Point, idx: usize) -> &WhiteLaw {
        let damage = self.damage(x);
        let level = damage.white_modes * usize::from(x.auras.berserk()) + usize::from(x.reck > 0);
        let i = 2 * (2 * level + usize::from(x.s.enrage > 0))
            + usize::from(self.speed.wild_ready(&x.speed));
        &damage.white[i][idx]
    }

    // Only the two-hit, eligible pair merges outcomes with different
    // swing deadlines. Refine that one edge using the same ticket. Its
    // damage was integrated above the branch and its rage stays fixed.
    fn contacts<'a>(
        &'a self,
        x: &Point,
        index: usize,
        draw: &mut Option<Ticket>,
    ) -> impl Iterator<Item = (&'a WhiteEdge, f64, bool)> {
        let edges = self.white(x, index).edges();
        let mut p = weights::<7>(
            std::array::from_fn(|i| edges.get(i).map_or(0., |e| e.probability)),
            draw,
        );
        let mut late = [false; 7];
        let mut split = None;
        if index == 2 && self.timing.whole_ms && self.speed.wild_ready(&x.speed) {
            let first = usize::from(x.off_first);
            for (i, e) in edges.iter().enumerate() {
                if p[i] == 0. || !e.trigger {
                    continue;
                }
                let hit = [e.main_hit, e.off_hit];
                if !hit[first] {
                    late[i] = true;
                } else if hit[1 - first] {
                    let ordinary = self
                        .white(x, first)
                        .edges()
                        .iter()
                        .filter(|a| !a.trigger && (a.main_hit || a.off_hit))
                        .map(|a| a.probability)
                        .sum::<f64>();
                    let crit = self
                        .white(x, 1 - first)
                        .edges()
                        .iter()
                        .filter(|b| b.trigger)
                        .map(|b| b.probability)
                        .sum::<f64>();
                    let q = ordinary * crit / e.probability;
                    let [early, second] = weights([1. - q, q], draw);
                    split = Some((e, p[i] * second, true));
                    p[i] *= early;
                }
            }
        }
        edges
            .iter()
            .zip(p)
            .zip(late)
            .map(|((e, p), b)| (e, p, b))
            .chain(split)
    }

    fn period(&self, i: usize, speed: Speed) -> Result<u64, Failure> {
        let period = (self.periods[i] * speed.swing_time).round() as u64 * 3000;
        if period == 0 {
            return Err(Error::Stats.into());
        }
        Ok(period)
    }

    // M70 action.cpp:236,2010 and attack.cpp:335–364. On a crit
    // from the second hand the first has already started a rounded swing.
    fn contact(&self, x: &mut Point, old: Speed, trigger: bool, late: bool) -> Result<(), Failure> {
        if late {
            let i = usize::from(x.off_first);
            x.hands[i] = self.period(i, old)?;
        }
        self.repeat(x, old, trigger)
    }

    // A repeating swing is scheduled after its crit trigger. Only an
    // unfinished swing carries progress from the old clock. Rescaling
    // an already rounded new period would round it twice.
    fn repeat(&self, x: &mut Point, old: Speed, trigger: bool) -> Result<(), Failure> {
        // A running hand can round down to the current instant. It still
        // owes its contact even when the other hand just fired.
        let due = x.hands.map(|t| t == 0);
        let speed = if trigger {
            self.speed.grant(&mut x.speed, Trigger::WhiteCrit)?;
            self.rescale(x, old)?;
            self.speed(x)
        } else {
            old
        };
        for (i, fired) in due.into_iter().enumerate() {
            if fired {
                x.hands[i] = self.period(i, speed)?;
            }
        }
        // A newly started swing follows an already scheduled one at a
        // tie. If both restarted together their original order persists.
        x.off_first =
            self.timing.whole_ms && x.hands[0] == x.hands[1] && due[0] && (x.off_first || !due[1]);
        Ok(())
    }
}

impl Point {
    fn level(&self) -> usize {
        2 * usize::from(self.auras.berserk()) + usize::from(self.reck > 0)
    }
    #[inline]
    fn gain(&mut self, m: &Model, spend: Rage, gain: Rage) -> Result<Rage, Failure> {
        let balance = m
            .rage
            .balance(self.s.rage, spend, gain)?
            .ok_or(Error::Stats)?;
        self.s.rage = balance.remaining;
        Ok(balance.wasted)
    }
}

impl<'a> View<'a> {
    fn phases(&self, x: &Point) -> &'a Phases {
        self.phases_for(self.h, x)
    }
    fn phases_for(&self, h: &'a Horizon, x: &Point) -> &'a Phases {
        let phases = h
            .variable
            .as_ref()
            .and_then(|v| v.active_power(x))
            .map_or(&h.phases, |b| &b.phases);
        let t = &phases[h.map[self.hp.index(x.elapsed)]];
        t.stacks
            .as_ref()
            .map_or(&t.phases, |s| s.level(&t.phases, x.auras.berserk()))
    }
    #[inline]
    fn model(&self, x: &Point) -> &'a Model {
        &self.law.damage(x).snapshots[2 * x.level() + usize::from(x.s.storm.0 > 0)]
            [self.hp.index(x.elapsed)]
    }
    fn slayer_at(&self, x: &Point) -> Option<&'a Slayer> {
        self.law
            .active_power(x)
            .map_or(self.slayer, |b| b.slayer.as_ref())
    }

    fn terms(&self, x: &Point) -> Result<&'a Terms, Failure> {
        Ok(&self.slayer_at(x).ok_or(Error::Entry)?.levels[x.level()])
    }
    fn factor(&self, x: &Point) -> f64 {
        self.slayer
            .map_or(1., |s| 1. + s.rules.per_stack * f64::from(x.spin.target))
    }

    fn initial(&self, _off_us: u64) -> Reward {
        Reward {
            damage: self.h.opening,
            #[cfg(feature = "slayer-audit")]
            audit: {
                let x = Point::default();
                let white = self.law.white(&x, if _off_us == 0 { 2 } else { 0 }).damage
                    * self.model(&x).physical;
                super::super::audit::Audit {
                    white,
                    swings: if _off_us == 0 { 2. } else { 1. },
                    charge: self.h.opening - white,
                    ..Default::default()
                }
            },
            ..Default::default()
        }
    }

    fn open(
        &self,
        off_us: u64,
        draw: &mut Option<Ticket>,
        _initial: &mut Reward,
        mut emit: impl FnMut(Point, f64),
    ) -> Result<(), Failure> {
        let mut x = Point::default();
        x.s.fresh_meat = self.h.base.fresh_meat;
        let model = self.model(&x);
        let speed = self.law.speed(&x);
        let idx = if off_us == 0 { 2 } else { 0 };
        for (edge, q, late) in self.law.contacts(&x, idx, draw) {
            if q == 0. {
                continue;
            }
            let mut y = x;
            let delay = match (&self.h.delay, &*draw) {
                (Some(d), Some(u)) => d.offset(u.0) * 1000,
                _ => off_us,
            };
            let _white = y.gain(model, Rage::default(), edge.rage)?;
            let _charge = y.gain(model, Rage::default(), self.law.charge)?;
            #[cfg(feature = "slayer-audit")]
            {
                _initial.audit.raw_rage += q * (edge.rage.points() + self.law.charge.points());
                _initial.audit.wasted_rage += q * (_white.points() + _charge.points());
            }
            y.hands = [0, 3 * delay];
            self.law.contact(&mut y, speed, edge.trigger, late)?;
            emit(y, q);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::super::tests::{build, candidate};
    use super::*;
    use crate::fury::rotation::hybrid::Pull;
    pub(super) fn thane(extra: &[u32]) -> Horizon {
        use crate::fury::Fury;
        let ids = [112261, 112265, 112277, 117400, 117402, 117404]
            .into_iter()
            .chain(extra.iter().copied())
            .map(|id| {
                (
                    id,
                    if id == 137003 && extra.contains(&137002) {
                        2
                    } else {
                        1
                    },
                )
            })
            .collect::<Vec<_>>();
        let build = Fury::new(&ids).unwrap();
        Horizon::prepare_thane_variable_pull(&[candidate(&build)], Pull::default(), 1)
            .unwrap()
            .pop()
            .unwrap()
    }

    pub(super) fn model(ids: &[u32]) -> Horizon {
        Horizon::prepare_slayer_variable_pull(&[candidate(&build(ids))], Pull::default(), 1)
            .unwrap()
            .pop()
            .unwrap()
    }

    #[test]
    fn compiled_snapshots_alias_the_original_models_in_every_health_band() {
        for h in [
            model(&[]),
            model(&[112281, 112301, 137004, 137003]),
            thane(&[112281, 112285, 137002, 137003, 137004]),
        ] {
            let law = h.variable.as_ref().unwrap();
            let hp = Health::new(120_000_000).unwrap();
            let v = law.view(&h, hp).unwrap();
            for level in 0..=law.auras.levels() {
                for reck in [false, true] {
                    for avatar in [false, true] {
                        for (i, elapsed) in [0, 234_000_000, 234_000_001, 288_000_000]
                            .into_iter()
                            .enumerate()
                        {
                            let t = &h.phases[h.map[i]];
                            let p = t
                                .stacks
                                .as_ref()
                                .map_or(&t.phases, |s| s.level(&t.phases, level));
                            let index = 4 * usize::from(level)
                                + 2 * usize::from(reck)
                                + usize::from(avatar);
                            let original = p.snapshot(reck, avatar);
                            assert!(std::ptr::eq(original, &*law.damage.snapshots[index][i]));
                            if level == 0 {
                                let mut x = Point {
                                    elapsed,
                                    reck: u64::from(reck),
                                    ..Default::default()
                                };
                                x.s.storm.0 = u32::from(avatar);
                                assert!(std::ptr::eq(v.model(&x), original));
                            }
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn passive_berserk_rows_match_both_hands_without_a_manual_cast() {
        use crate::fury::Fury;
        for avatar in [false, true] {
            let ids = [112261, 112265, 112277, 117400, 119139, 134032, 137004]
                .into_iter()
                .chain(avatar.then_some(117402))
                .map(|id| (id, 1))
                .collect::<Vec<_>>();
            let build = Fury::new(&ids).unwrap();
            let c = candidate(&build);
            let h = Horizon::prepare_thane_variable_charge(&[c], 1)
                .unwrap()
                .pop()
                .unwrap();
            let law = h.variable.as_ref().unwrap();
            assert_eq!(law.damage.white_modes, 1);
            assert_eq!(law.auras.levels(), 10);
            let mut x = Point::default();
            x.auras.manual(&law.auras).unwrap();
            let mut first = None;
            for k in 0..=10 {
                assert_eq!(x.auras.berserk(), k);
                for phase in &h.phases {
                    let p = phase.stacks.as_ref().unwrap().level(&phase.phases, k);
                    assert!(p.cast().is_none());
                    assert!(p.up.bleed.is_none() && !p.up.replaced);
                    assert_eq!(p.up.avatar, avatar);
                }
                let (stats, _) = build
                    .precombat_with_berserk(c.race, c.items, c.full_plate, k)
                    .unwrap();
                for enraged in [false, true] {
                    x.s.enrage = u64::from(enraged);
                    let direct = build
                        .auto_attacks(
                            c.race,
                            &stats,
                            c.weapons,
                            Active {
                                enraged,
                                ..Default::default()
                            },
                        )
                        .unwrap();
                    for (i, hand) in [White::Main, White::Off, White::Both]
                        .into_iter()
                        .enumerate()
                    {
                        let fresh = direct.wild(hand, law.speed.wild_ready(&x.speed)).unwrap();
                        let cached = law.white(&x, i);
                        assert_eq!(cached.damage, fresh.damage);
                        assert_eq!(cached.edges().len(), fresh.edges().len());
                        for (a, b) in cached.edges().iter().zip(fresh.edges()) {
                            assert_eq!(
                                (a.rage, a.damage, a.probability),
                                (b.rage, b.damage, b.probability)
                            );
                        }
                    }
                }
                let damage = law.white(&x, 2).damage;
                if k == 0 {
                    first = Some(damage);
                }
                if k == 10 {
                    assert!(damage > first.unwrap());
                    break;
                }
                x.auras.rampage(&law.auras).unwrap();
                x.auras.advance(&law.auras, 3 * 750_000).unwrap();
            }
            x.auras.advance(&law.auras, 3 * 8_000_000).unwrap();
            assert_eq!(x.auras.berserk(), 0);
            assert_eq!(law.white(&x, 2).damage, first.unwrap());
        }
    }

    #[test]
    fn passive_berserk_changes_damage_and_unused_modifiers_do_not() {
        for seed in [107, 1187] {
            let evaluate = |extra: &[u32]| {
                let h = thane(extra);
                let (rows, _) = Horizon::compare(&[h], 120_000_000, seed, 32, 1).unwrap();
                (rows[0].dps, rows[0].rampage_casts)
            };
            let base = evaluate(&[]);
            let passive = evaluate(&[137004]);
            let unused = evaluate(&[137004, 119139, 134032]);
            assert_eq!(passive, unused);
            assert!(passive.0 > base.0);
            assert_eq!(passive.1, base.1);
            let active = evaluate(&[137004, 112281]);
            let replaced = evaluate(&[137004, 112281, 119139]);
            assert_ne!(active, replaced);
            println!("seed={seed} base={base:?} passive={passive:?} unused={unused:?} active={active:?} replaced={replaced:?}");
        }
    }

    #[test]
    fn only_equivalent_thane_phases_share_preparation_and_draws() {
        use crate::fury::Fury;
        use std::sync::Arc;
        let inputs = [
            0, 112188, 112284, 117394, 136069, 112224, 112271, 117404, 136822,
        ]
        .map(|extra| {
            let ids = [112261, 112265, 112277, 117400, 117402, extra]
                .into_iter()
                .filter(|&id| id != 0)
                .map(|id| (id, 1))
                .collect::<Vec<_>>();
            Fury::new(&ids).unwrap()
        });
        let candidates = inputs.each_ref().map(candidate);
        assert!(matches!(
            Horizon::prepare_thane_variable_charge(&candidates, 2),
            Err(Failure::UnsupportedTalent(136822))
        ));
        let m = Horizon::prepare_thane_variable_charge(&candidates[..8], 2).unwrap();
        for (i, h) in m.iter().enumerate() {
            assert_eq!(Arc::ptr_eq(&h.phases[0], &m[0].phases[0]), i < 4);
            assert_eq!(m[0].share(h).is_some(), i <= 4);
            assert!(!Arc::ptr_eq(&h.phases[0], &h.phases[1]));
        }
        let (all, _) = Horizon::compare(&m, 20_000_000, 535, 64, 3).unwrap();
        for i in 0..8 {
            let separate = Horizon::prepare_thane_variable_charge(&candidates[i..=i], 1).unwrap();
            let (own, _) = Horizon::compare(&separate, 20_000_000, 535, 64, 1).unwrap();
            assert!((all[i].dps - own[0].dps).abs() < 1e-8);
            assert!((all[i].lightning_dps - own[0].lightning_dps).abs() < 1e-8);
            assert_eq!(all[i].rampage_casts, own[0].rampage_casts);
        }
    }

    #[test]
    fn queue_waits_for_the_actual_cooldown_without_losing_a_white_contact() {
        let mut h = model(&[]);
        h.set_slayer_timing(SlayerTiming {
            queue_ms: 250,
            whole_ms: true,
            ..Default::default()
        })
        .unwrap();
        let law = h.variable.as_ref().unwrap();
        let v = law.view(&h, Health::new(50_000_000).unwrap()).unwrap();
        let mut x = Point {
            hands: [100 * 3000, 500 * 3000],
            ..Point::default()
        };
        x.s.debt = 100_000_000;
        x.s.bt = 250 * 3000;
        let mut outside = x;
        outside.s.bt += 1;
        assert_eq!(
            v.decide(&mut outside, &mut Reward::default()).unwrap().0,
            Some(Action::Whirlwind)
        );
        let mut mass = 0.;
        let expected = law.white(&x, 0).damage * v.model(&x).physical;
        let mut check = |mut y: Point, p: f64, r: Reward| {
            assert_eq!(y.queued, Some(Action::Bloodthirst));
            assert_eq!((y.elapsed, y.s.bt), (250 * 3000, 0));
            assert!((r.damage - expected).abs() < 1e-8);
            assert!(y.hands[0] > 0);
            assert_eq!(
                v.decide(&mut y, &mut Reward::default())?.0,
                Some(Action::Bloodthirst)
            );
            assert_eq!(y.queued, None);
            mass += p;
            Ok(())
        };
        v.row(x, &mut None, &mut check).unwrap();
        v.row(x, &mut Some(Ticket(0.52)), &mut check).unwrap();
        assert!((mass - 2.).abs() < 1e-10);
    }

    #[test]
    fn queue_rechecks_the_replacement_and_keeps_bladestorm_readiness_strict() {
        let mut h = model(&[112281, 112284]);
        h.set_slayer_timing(SlayerTiming {
            queue_ms: 250,
            poll: SlayerPoll::FixedMs(100),
            ..Default::default()
        })
        .unwrap();
        let law = h.variable.as_ref().unwrap();
        let v = law.view(&h, Health::new(50_000_000).unwrap()).unwrap();
        let mut x = Point {
            queued: Some(Action::Bloodbath),
            ..Point::default()
        };
        assert_eq!(
            v.decide(&mut x, &mut Reward::default()).unwrap(),
            (None, 300_000)
        );
        assert_eq!(x.queued, None);
        x.s.rage = v.model(&x).cost;
        x.s.enrage = 4_000_000;
        x.reck = 3_000_000;
        x.cooldown = 30_000_000;
        x.spin.cd = 120_000;
        assert_eq!(
            v.decide(&mut x, &mut Reward::default()).unwrap(),
            (None, 120_000)
        );
        assert_eq!(x.queued, Some(Action::Bladestorm));
        x.queued = None;
        x.spin.cd = 0;
        assert_eq!(
            v.decide(&mut x, &mut Reward::default()).unwrap().0,
            Some(Action::Rampage)
        );
    }

    #[test]
    fn haste_rescheduled_charge_preserves_a_pending_rampage_tail() {
        let mut h = model(&[112259, 112275]);
        h.set_slayer_timing(SlayerTiming::M70).unwrap();
        let law = h.variable.as_ref().unwrap();
        let v = law.view(&h, Health::new(4_000_000).unwrap()).unwrap();
        for tail in [100, 124] {
            let mut x = Point {
                hands: [99 * 3000, 500 * 3000],
                last_charge: true,
                queued: Some(Action::RagingBlow),
                tail: tail * 3000,
                ..Point::default()
            };
            // Frenzy expires 1 ms before recharge. The rescaled charge
            // still takes 1 ms, but its queue loses the extra millisecond.
            law.speed
                .grant(&mut x.speed, Trigger::FourthRampageHit)
                .unwrap();
            x.speed.advance((law.speed.frenzy_ms - 98) * 3000);
            x.s.debt =
                law.timing
                    .ready_debt(v.model(&x).strikes.ready_debt, law.recharge, law.speed(&x))
                    + 99 * 3000;
            assert_eq!(v.pending_delay(&x), 100 * 3000);
            let mut n = 0;
            v.row(x, &mut None, |y, _, _| {
                assert_eq!(y.elapsed, 99 * 3000);
                assert_eq!(y.tail, (tail - 99) * 3000);
                n += 1;
                Ok(())
            })
            .unwrap();
            assert!(n > 0);
        }
    }

    #[test]
    fn fixed_retries_wake_when_bolt_becomes_queueable() {
        let mut h = model(&[112284, 112198, 117417]);
        h.set_slayer_timing(SlayerTiming::M70_FIXED).unwrap();
        let law = h.variable.as_ref().unwrap();
        let v = law.view(&h, Health::new(4_000_000).unwrap()).unwrap();
        let mut x = Point::default();
        x.spin.remaining = 150 * 3000;
        x.spin.bolt = 300 * 3000;
        assert_eq!(
            v.decide(&mut x, &mut Reward::default()).unwrap(),
            (None, 100 * 3000)
        );
    }

    #[test]
    fn frenzy_waits_past_the_fourth_rampage_contact() {
        let mut h = model(&[112275]);
        h.set_slayer_timing(SlayerTiming::M70).unwrap();
        let law = h.variable.as_ref().unwrap();
        for (us, expected) in [(899_999, 0), (900_000, 0), (929_999, 0), (930_000, 1)] {
            let v = law.view(&h, Health::new(us).unwrap()).unwrap();
            let mut x = Point {
                hands: [5_000_000; 2],
                ..Point::default()
            };
            x.s.rage = v.model(&x).cost;
            let mut mass = 0.;
            v.row(x, &mut None, |y, p, r| {
                assert_eq!(r.rampages, 1.);
                assert_eq!(y.speed.buffs().frenzy, expected);
                mass += p;
                Ok(())
            })
            .unwrap();
            assert!((mass - 1.).abs() < 1e-10);
        }
    }

    #[test]
    fn only_a_partial_swing_rescales_on_a_critical() {
        let mut h = model(&[112224]);
        let law = h.variable.as_mut().unwrap();
        // Non-integral period after a crit, with an unfinished off hand.
        law.periods = [3601., 3601.];
        let mut x = Point::default();
        x.hands = [0, 150_000];
        let old = law.speed(&x);
        law.repeat(&mut x, old, true).unwrap();
        // Wild Strikes rank 1 gives 1% passive haste and a 10% proc.
        // Round 3601 / (1.01 * 1.10) once. A running timer skips the
        // passive term because its original deadline already included it.
        assert_eq!(x.hands, [3241 * 3000, 136_364]);
        let before = x.hands;
        let old = law.speed(&x);
        x.hands[1] = 0;
        law.repeat(&mut x, old, false).unwrap();
        assert_eq!(x.hands, [before[0]; 2]);
    }

    #[test]
    fn a_crit_does_not_skip_the_off_hand_rounded_down_to_now() {
        let mut h = model(&[112224]);
        let law = h.variable.as_mut().unwrap();
        law.timing.whole_ms = true;
        let mut x = Point {
            hands: [0, 3000],
            ..Point::default()
        };
        law.repeat(&mut x, law.speed(&Point::default()), true)
            .unwrap();
        assert_eq!(x.hands[1], 0);
        assert!(x.hands[0] > 0);
        let speed = law.speed(&x);
        law.repeat(&mut x, speed, false).unwrap();
        assert!(x.hands[1] > 0);
    }

    #[test]
    fn simultaneous_white_hit_precedes_unhinged_on_the_last_pair() {
        let h = model(&[112284, 136074, 112268, 112272, 117407]);
        let law = h.variable.as_ref().unwrap();
        let v = law.view(&h, Health::new(1000).unwrap()).unwrap();
        let mut x = Point::default();
        x.s.fresh_meat = true;
        x.spin.remaining = 3000;
        x.spin.tick = 3000;
        x.spin.odd = true;
        x.hands = [3000, 90_000];
        let before = law.white(&x, 0).damage * v.model(&x).physical;
        let mut mass = 0.;
        let mut check = |y: Point, q: f64, r: Reward| {
            assert_eq!(y.elapsed, 3000);
            assert!(y.s.enrage > 0);
            assert_eq!(r.bladestorm_ticks, 1.);
            assert_eq!(r.unhinged_bt, 1.);
            assert!((r.damage - r.bladestorm - r.slayer - r.unhinged - before).abs() < 1e-8);
            mass += q;
            Ok(())
        };
        v.row(x, &mut None, &mut check).unwrap();
        v.row(x, &mut Some(Ticket(0.7)), &mut check).unwrap();
        assert!((mass - 2.).abs() < 1e-10);
    }
}

#[cfg(test)]
mod sync;

#[cfg(test)]
mod choices;

#[cfg(test)]
mod blood_fury;
#[cfg(test)]
mod projection;

#[cfg(test)]
mod rend_sharing;
