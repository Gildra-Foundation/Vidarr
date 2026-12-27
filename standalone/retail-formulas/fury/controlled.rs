//! Controlled APLs in tests/controlled.simc and tests/probe.simc.
//! Takes already converted stats. Only the probe talents and action list are supported.
use super::{Fury, Strike, StrikePlan};
use crate::critical::CriticalDamage;
use retail_combat::{Actor, Error, Event, Kind, Ms, Output, Sink, Window};

/// Fully converted combat stats. Haste, crit and versatility are fractions.
#[derive(Clone, Copy)]
pub struct CombatStats {
    pub main_ap: f64,
    pub off_ap: f64,
    pub mastery_points: f64,
    pub crit: f64,
    pub critical: CriticalDamage,
    pub raid_bonuses: crate::raid::Bonuses,
    pub rating_source: Option<([f64; 4], ProbeRace)>,
    pub haste: f64,
    pub versatility: f64,
    pub armor_reduction: f64,
}
/// Supported racial passives for the unbuffed
/// stationary probe. Food and racial actives are outside this control.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ProbeRace {
    Human,
    Pandaren,
    Dwarf,
    MagharOrc,
}
impl ProbeRace {
    pub fn from_profile(text: &str) -> Result<Self, crate::Error> {
        let field = |name: &str| {
            let mut rows = text.lines().filter_map(|s| s.trim().strip_prefix(name));
            let value = rows.next().ok_or(crate::Error::Entry)?;
            if rows.next().is_some() {
                return Err(crate::Error::Entry);
            }
            Ok(value)
        };
        if field("level=")? != "90" || field("spec=")? != "fury" {
            return Err(crate::Error::Spec);
        }
        match field("race=")? {
            "human" => Ok(Self::Human),
            "dwarf" => Ok(Self::Dwarf),
            "maghar_orc" => Ok(Self::MagharOrc),
            "pandaren" => Ok(Self::Pandaren),
            _ => Err(crate::Error::Entry),
        }
    }

    /// Total strength from all items, total ratings before race, and weapon DPS.
    /// Armor conversion and talent modifiers run later in SlayerTalents.
    pub fn stats(
        self,
        strength: f64,
        ratings: [f64; 4],
        dps: [f64; 2],
    ) -> Result<(CombatStats, f64), crate::Error> {
        if [strength, dps[0], dps[1]]
            .iter()
            .any(|v| !v.is_finite() || *v < 0.)
        {
            return Err(crate::Error::Stats);
        }
        let id = match self {
            Self::Human => 1,
            Self::Dwarf => 3,
            Self::MagharOrc => crate::ratings::MAGHAR_ORC,
            Self::Pandaren => 24,
        };
        let ap = f64::from(crate::ratings::Attributes::base(72, id)?.strength) + strength;
        let [main_ap, off_ap] = dps.map(|v| ap + (6. * v).floor());
        if !main_ap.is_finite() || !off_ap.is_finite() {
            return Err(crate::Error::Overflow);
        }
        let stats = CombatStats {
            main_ap,
            off_ap,
            ..CombatStats::probe()
        }
        .ratings(ratings, self)?;
        Ok((stats, ap))
    }
}
impl CombatStats {
    fn power(&self, build: &Fury) -> f64 {
        // player_t rounds the raid multiplier, then warrior_t applies
        // Battlefield Commander. Both hands and white swings share it.
        let raid = ((1. + self.raid_bonuses.attack_power) * 1000.).round() * 0.001;
        raid * build.power_factor()
    }

    /// Replace the probe's secondary stats from total ratings, including
    /// The Human Spirit. The unmodified Fury baseline is 5% crit and 8 mastery.
    pub fn human_ratings(self, raw: [f64; 4]) -> Result<Self, crate::Error> {
        self.ratings(raw, ProbeRace::Human)
    }
    fn ratings(mut self, raw: [f64; 4], race: ProbeRace) -> Result<Self, crate::Error> {
        let r = crate::ratings::Ratings::secondary(raw);
        let b = match race {
            ProbeRace::Human => r.human()?,
            ProbeRace::Pandaren | ProbeRace::Dwarf | ProbeRace::MagharOrc => r.convert([1.; 4])?,
        };
        self.critical = if race == ProbeRace::Dwarf {
            CriticalDamage::mountain()
        } else {
            CriticalDamage::default()
        };
        self.rating_source = Some((raw, race));
        self.crit = 0.05 + b.crit;
        self.haste = b.haste;
        self.mastery_points = 8. + b.mastery_points + self.raid_bonuses.mastery_points;
        self.versatility = b.damage_versatility + self.raid_bonuses.versatility;
        Ok(self)
    }

    pub fn probe() -> Self {
        Self {
            main_ap: 1427.,
            off_ap: 1427.,
            mastery_points: 8.,
            raid_bonuses: Default::default(),
            rating_source: None,
            critical: CriticalDamage::default(),
            crit: 0.05 + 133. / 4600.,
            haste: 33. / 4400.,
            versatility: 0.,
            armor_reduction: 0.3,
        }
    }
}
fn duration(id: u32) -> Ms {
    let Some(crate::Lifetime::Finite(t)) = crate::spell(id).unwrap().timing.duration else {
        panic!("missing duration for {id}")
    };
    t
}

struct Bleed {
    critical: CriticalDamage,
    tick: [f64; 2],
    ticks: retail_combat::periodic::ExtendedTicks,
}

impl Bleed {
    fn prepare(id: u32, stats: CombatStats) -> Result<Self, crate::Error> {
        use crate::{spell, Op, Stats, Value};
        let dot = spell(id).unwrap();
        let bleed = dot
            .effects()
            .find(|e| e.effect.op == Op::DamageTick)
            .ok_or(crate::Error::Entry)?;
        let input = Stats {
            effective_ap: stats.main_ap,
            mastery_points: stats.mastery_points,
            ..Stats::default()
        };
        let Value::Number(Op::DamageTick, amount) = bleed.evaluate(input)? else {
            unreachable!()
        };
        let aura = spell(137050)
            .unwrap()
            .effects()
            .find_map(|e| e.amount_factor(dot, true))
            .unwrap();
        let mastery = spell(76856).unwrap().effects().nth(1).unwrap();
        let Value::Number(Op::Mastery, m) = mastery.evaluate(input)? else {
            unreachable!()
        };
        let tick = amount * aura * (1. + stats.versatility);
        let interval = (bleed.effect.period * 1000.) as Ms;
        Ok(Self {
            critical: stats.critical,
            tick: [tick, tick * (1. + m)],
            ticks: retail_combat::periodic::ExtendedTicks::new(interval, duration(id))
                .map_err(|_| crate::Error::Entry)?,
        })
    }

    fn amount(&self, enraged: f64, crit: f64) -> f64 {
        let [base, active] = self.tick;
        (base + (active - base) * enraged) * self.critical.expected(crit)
    }
}

#[derive(Default)]
struct Jade {
    extension: Ms,
    extensions: u8,
    crit: f64,
    stacks: u8,
}

struct Abandon {
    jade: Jade,
    cooldown: Ms,
    duration: Ms,
    bonus_crit: f64,
    bonus_damage: [f64; 6],
    bleed: Bleed,
}

pub struct Plan {
    abandon: Option<Abandon>,
    strikes: StrikePlan,
    bt_cd: Ms,
    rb_cd: Ms,
    rb_capacity: u16,
    gcd: Ms,
    enrage: Ms,
    critical: CriticalDamage,
    direct_factor: f64,
    crit: f64,
    proc_chance: f64,
    fresh_meat: bool,
    crit_bonus: f64,
    bt_crit: f64,
    rb_crit: f64,
    extension: Ms,
}

// Historical fixtures assume these ranks. Imported trees use only their selected ranks.
const CONTROL_RANKS: [(u32, u8); 3] = [(112266, 2), (112292, 2), (112299, 2)];

impl Plan {
    pub fn prepare() -> Self {
        Self::from_stats(CombatStats::probe()).unwrap()
    }
    pub fn from_stats(stats: CombatStats) -> Result<Self, crate::Error> {
        Self::from_talents(stats, &Fury::new(&CONTROL_RANKS)?)
    }

    fn from_talents(stats: CombatStats, build: &Fury) -> Result<Self, crate::Error> {
        if ![
            stats.crit,
            stats.armor_reduction,
            stats.haste,
            stats.versatility,
        ]
        .iter()
        .all(|v| v.is_finite() && *v >= 0.)
            || stats.crit > 1.
            || stats.armor_reduction > 1.
            || stats.haste > 1.
            || stats.versatility > 1.
        {
            return Err(crate::Error::Stats);
        }
        let bt = crate::spell(23881).unwrap().timing;
        let rb = crate::spell(85288).unwrap().timing;
        let hasted = |t: Ms| (t as f64 / (1. + stats.haste)) as Ms;
        let rank = |key| build.entry(key).map_or(0, |t| t.rank());
        let crit_bonus = if let Some(spite) = build.entry(112266) {
            crate::shared_modifier(&StrikePlan::IDS, |target| {
                spite
                    .effects()
                    .find_map(|e| e.critical_bonus_factor(target.id))
            })?
        } else {
            1.
        };
        Ok(Self {
            abandon: None,
            strikes: StrikePlan::prepare(
                stats.main_ap,
                stats.off_ap,
                stats.mastery_points,
                rank(112266),
                rank(112299),
            )?,
            bt_cd: hasted(bt.cooldown_ms.unwrap()),
            rb_capacity: rb.charges.unwrap().count,
            rb_cd: hasted(rb.charges.unwrap().recharge_ms),
            gcd: hasted(bt.gcd_ms.unwrap()).max(750),
            enrage: duration(184362),
            critical: stats.critical,
            crit: stats.crit,
            direct_factor: (1. - stats.armor_reduction) * (1. + stats.versatility),
            fresh_meat: false,
            proc_chance: build.trigger_chance(Strike::Bloodthirst, false).unwrap(),
            crit_bonus: crit_bonus * stats.critical.bonus(),
            rb_crit: stats.crit,
            bt_crit: (stats.crit + build.raw(112292, 1) / 100.).min(1.),
            extension: (build.extension_seconds(true, false) * 1000.) as Ms,
        })
    }

    pub fn reckless_abandon(stats: CombatStats) -> Result<Self, crate::Error> {
        Self::abandon_for(stats, &Fury::new(&CONTROL_RANKS)?)
    }
    fn abandon_for(stats: CombatStats, build: &Fury) -> Result<Self, crate::Error> {
        use crate::spell;
        let mut plan = Self::from_talents(stats, build)?;
        let bleed = Bleed::prepare(113344, stats)?;
        plan.abandon = Some(Abandon {
            jade: Jade::default(),
            cooldown: spell(1719).unwrap().timing.cooldown_ms.unwrap(),
            duration: duration(1719),
            bonus_crit: super::raw(1719, 4) / 100.,
            bonus_damage: StrikePlan::IDS.map(|id| {
                spell(1719)
                    .unwrap()
                    .effects()
                    .filter_map(|m| m.critical_bonus_factor(id))
                    .product()
            }),
            bleed,
        });
        Ok(plan)
    }

    pub fn start(&self) -> Rotation<'_> {
        Rotation {
            plan: self,
            reck_ready: if self.abandon.is_some() { 0 } else { Ms::MAX },
            reck_until: 0,
            jade_extensions: 0,
            jade_stacks: 0,
            temporary_crit: 0.,
            jade_ms: 0,
            target: None,
            fresh_meat: self.fresh_meat,
            sampled_crit: None,
            bleed_factor: 1.,
            dot: self.abandon.as_ref().map(|a| a.bleed.ticks.clone()),
            enrage_ms: 0.,
            reck_ms: 0,
            expected_crits: [0.; 7],
            bt: 0,
            bt_interval: self.bt_cd,
            rb_guard: true,
            rb: retail_combat::charges::Pool::new(self.rb_capacity, self.rb_cd).unwrap(),
            rb_factor: 1.,
            rb_critical: 1.,
            gcd: 0,
            states: vec![(0, 1.)],
            scratch: Vec::with_capacity(8),
            casts: [0; 2],
        }
    }
}

pub struct Rotation<'a> {
    plan: &'a Plan,
    target: Option<u32>,
    fresh_meat: bool,
    reck_ready: Ms,
    reck_until: Ms,
    jade_extensions: u8,
    jade_stacks: u8,
    temporary_crit: f64,
    pub jade_ms: Ms,
    sampled_crit: Option<bool>,
    bleed_factor: f64,
    dot: Option<retail_combat::periodic::ExtendedTicks>,
    pub enrage_ms: f64,
    pub reck_ms: Ms,
    /// StrikePlan::IDS order, then Bloodbath bleed.
    pub expected_crits: [f64; 7],
    bt: Ms,
    bt_interval: Ms,
    rb_guard: bool,
    rb: retail_combat::charges::Pool,
    rb_factor: f64,
    rb_critical: f64,
    gcd: Ms,
    // Distribution of absolute Enrage expiration times.
    states: Vec<(Ms, f64)>,
    scratch: Vec<(Ms, f64)>,
    pub casts: [usize; 2],
}

impl Rotation<'_> {
    fn rb_ready(&self) -> Ms {
        if self.rb.available() > 0 {
            0
        } else {
            // SimC queues the next cast one millisecond after a multi-charge event.
            self.rb.next_recharge().unwrap() + u64::from(self.rb_guard && self.plan.rb_capacity > 1)
        }
    }
    fn after_bloodthirst(&mut self, now: Ms, chance: f64) {
        self.scratch.clear();
        let p = self.plan;
        // The first normal or background hit consumes the same target flag.
        let proc = if std::mem::take(&mut self.fresh_meat) {
            1.
        } else {
            p.proc_chance
        };
        for &(until, mass) in &self.states {
            for (trigger, prob) in [(true, proc), (false, 1. - proc)] {
                let end = if trigger { now + p.enrage } else { until };
                for (n, crit) in [(1, 1. - chance), (2, chance)] {
                    let expiry = if end > now { end + n * p.extension } else { 0 };
                    let weight = mass * prob * crit;
                    if let Some((_, w)) = self.scratch.iter_mut().find(|(t, _)| *t == expiry) {
                        *w += weight;
                    } else {
                        self.scratch.push((expiry, weight))
                    }
                }
            }
        }
        std::mem::swap(&mut self.states, &mut self.scratch);
    }
}

impl Rotation<'_> {
    fn target(&mut self, w: &Window<'_>) -> Result<u32, Error> {
        if !w.phase.in_melee {
            return Err(Error::Unsupported);
        }
        self.single_enemy(w)
    }
    fn single_enemy(&mut self, w: &Window<'_>) -> Result<u32, Error> {
        // warrior_action_t::usable_moving allows movement within reach.
        // Losing contact requires separate swing and cast handling.
        if w.phase.enemies.len() != 1 || w.encounter_end > 3_600_000 {
            return Err(Error::Unsupported);
        }
        let target = w.phase.enemies[0];
        if self.target.replace(target).is_some_and(|id| id != target) {
            return Err(Error::Unsupported);
        }
        Ok(target)
    }
    fn activate(&mut self, now: Ms) {
        let p = self.plan;
        // Recklessness has no GCD here, but the APL can only start it when available.
        if now >= self.reck_ready.max(self.gcd) {
            let rec = p.abandon.as_ref().unwrap();
            self.reck_ready = now + rec.cooldown;
            self.reck_until = now + rec.duration;
            self.jade_extensions = 0;
            self.jade_stacks = 0;
        }
    }
    // The Jade buff disappears with Recklessness. Its global crit
    // bonus also reaches auto attacks, unlike Recklessness effect 4.
    fn jade_crit(&self, now: Ms) -> f64 {
        if self.jade_stacks > 0 && now < self.reck_until {
            f64::from(self.jade_stacks) * self.plan.abandon.as_ref().unwrap().jade.crit
        } else {
            0.
        }
    }
    fn enraged(&self, now: Ms) -> f64 {
        self.states
            .iter()
            .filter(|(t, _)| *t > now)
            .map(|(_, m)| m)
            .sum()
    }
    fn resolve<S: Sink>(
        &mut self,
        now: Ms,
        target: u32,
        out: &mut Output<'_, S>,
        strike: Option<StrikeFamily>,
        target_factor: f64,
    ) -> Result<(), Error> {
        let mut emit = |spell, amount| {
            out.emit(Event {
                source: 0,
                target,
                spell,
                kind: Kind::Damage,
                amount: amount * target_factor,
            })
        };
        self.impacts(now, strike, None, &mut emit)
    }

    /// A background Bloodthirst shares its bleed and Enrage transitions
    /// with the normal attack, without touching its cooldown or cast count.
    fn impacts(
        &mut self,
        now: Ms,
        strike: Option<StrikeFamily>,
        background: Option<f64>,
        emit: &mut impl FnMut(u32, f64) -> Result<(), Error>,
    ) -> Result<(), Error> {
        if strike.is_none()
            && self
                .dot
                .as_ref()
                .and_then(|d| d.next_tick())
                .is_none_or(|t| t > now)
        {
            return Ok(());
        }
        let p = self.plan;
        let empowered = now < self.reck_until;
        let extra = self.temporary_crit
            + if empowered {
                p.abandon.as_ref().unwrap().bonus_crit + self.jade_crit(now)
            } else {
                0.
            };
        let crit = (p.crit + extra).min(1.);
        let enraged = self.enraged(now);
        if let Some(dot) = &mut self.dot {
            if dot.consume(now)? {
                let bleed = &p.abandon.as_ref().unwrap().bleed;
                // Bleeds bypass armor and do not inherit Spite or Cruelty.
                emit(113344, self.bleed_factor * bleed.amount(enraged, crit))?;
                self.expected_crits[6] += crit;
            }
        }
        if let Some(selected) = strike {
            let mut hit = |i: usize, chance: f64| {
                let id = StrikePlan::IDS[i];
                let damage = |active| p.strikes.direct(id, active).unwrap();
                let base = (damage(false) * (1. - enraged) + damage(true) * enraged)
                    * if i >= 2 { self.rb_factor } else { 1. };
                self.expected_crits[i] += chance;
                let bonus = if empowered {
                    p.abandon.as_ref().unwrap().bonus_damage[i]
                } else {
                    1.
                };
                let bonus = if i >= 2 {
                    bonus * self.rb_critical
                } else {
                    bonus
                };
                emit(
                    id,
                    base * p.direct_factor
                        * (1. + chance * p.crit_bonus * bonus)
                        * background.unwrap_or(1.),
                )
            };
            if matches!(selected, StrikeFamily::Bloodthirst) {
                let chance = (p.bt_crit + extra).min(1.);
                hit(usize::from(empowered), chance)?;
                if empowered {
                    self.dot.as_mut().unwrap().apply(now)?;
                }
                let observed = self
                    .sampled_crit
                    .take()
                    .map_or(chance, |v| u8::from(v) as f64);
                self.after_bloodthirst(now, observed);
                if empowered {
                    let cap = p.abandon.as_ref().unwrap().jade.stacks;
                    self.jade_stacks = self.jade_stacks.saturating_add(1).min(cap);
                }
                if background.is_none() {
                    self.bt = now + self.bt_interval;
                    self.casts[0] += 1;
                }
            } else {
                let main = if empowered { 4 } else { 2 };
                let chance = (p.rb_crit + extra).min(1.);
                hit(main, chance)?;
                hit(main + 1, chance)?;
                if empowered {
                    let jade = &p.abandon.as_ref().unwrap().jade;
                    if self.jade_extensions < jade.extensions {
                        self.reck_until += jade.extension;
                        self.jade_extensions += 1;
                    }
                }
                self.rb.spend()?;
                self.rb_guard = true;
                self.casts[1] += 1;
            }
        }
        Ok(())
    }
    fn finish(&mut self, now: Ms, w: &Window<'_>, action: Ms) -> Result<Option<Ms>, Error> {
        let next = self
            .dot
            .as_ref()
            .and_then(|d| d.next_tick())
            .map_or(action, |t| t.min(action));
        let end = next.min(w.end);
        let uptime = self.reck_until.min(end).saturating_sub(now);
        self.reck_ms += uptime;
        if self.jade_stacks > 0 {
            self.jade_ms += uptime;
        }
        self.enrage_ms += self
            .states
            .iter()
            .map(|&(t, mass)| t.min(end).saturating_sub(now) as f64 * mass)
            .sum::<f64>();
        Ok(Some(next))
    }
}

impl Actor for Rotation<'_> {
    fn step<S: Sink>(
        &mut self,
        now: Ms,
        w: &Window<'_>,
        out: &mut Output<'_, S>,
    ) -> Result<Option<Ms>, Error> {
        let target = self.target(w)?;
        self.rb.advance(now)?;
        self.activate(now);
        let strike = now >= self.gcd.max(self.bt.min(self.rb_ready()));
        self.resolve(
            now,
            target,
            out,
            strike.then_some(if now >= self.bt {
                StrikeFamily::Bloodthirst
            } else {
                StrikeFamily::RagingBlow
            }),
            1.,
        )?;
        if strike {
            self.gcd = now + self.plan.gcd;
        }
        let action = self
            .gcd
            .max(self.bt.min(self.rb_ready()).min(self.reck_ready));
        self.finish(now, w, action)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use retail_combat::{Encounter, Phase};
    #[test]
    fn transition_conserves_probability_and_expires() {
        let plan = Plan::prepare();
        let mut actor = plan.start();
        for i in 0..800 {
            let now = i * plan.bt_cd;
            actor.after_bloodthirst(now, plan.bt_crit);
            let total: f64 = actor.states.iter().map(|(_, mass)| mass).sum();
            assert!((total - 1.).abs() < 1e-12);
            let active: f64 = actor
                .states
                .iter()
                .filter(|(t, _)| *t > now + plan.bt_cd)
                .map(|(_, p)| p)
                .sum();
            assert!((active - 0.3).abs() < 1e-12);
        }
    }
    #[test]
    fn stable_schedule_and_unsupported_modes() {
        let plan = Plan::prepare();
        let mut p = Phase {
            duration: 180000,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        };
        let sim = Encounter::new(vec![p.clone()]).unwrap();
        let mut actor = plan.start();
        let dps = sim.dps(&mut actor).unwrap();
        assert_eq!(actor.casts, [41, 20]);
        assert_eq!(sim.dps(&mut plan.start()), Ok(dps));
        p.enemies.push(2);
        assert_eq!(
            Encounter::new(vec![p]).unwrap().dps(&mut plan.start()),
            Err(Error::Unsupported)
        );
    }
}
#[cfg(test)]
#[test]
fn prepared_stats_change_timing_and_damage_independently() {
    let mut stats = CombatStats::probe();
    let p = Plan::from_stats(stats).unwrap();
    assert_eq!(
        (p.bt_cd, p.rb_cd, p.gcd, p.enrage),
        (4466, 7940, 1488, 4000)
    );
    stats.haste = 0.;
    stats.versatility = 0.1;
    let q = Plan::from_stats(stats).unwrap();
    assert_eq!((q.bt_cd, q.rb_cd, q.gcd), (4500, 8000, 1500));
    assert!((q.direct_factor / p.direct_factor - 1.1).abs() < 1e-12);
    stats.crit = f64::NAN;
    assert!(Plan::from_stats(stats).is_err());
}
#[derive(Clone, Copy)]
enum StrikeFamily {
    Bloodthirst,
    RagingBlow,
}

pub mod rage;
