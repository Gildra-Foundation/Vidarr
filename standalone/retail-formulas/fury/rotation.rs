//! Single-target stationary action rates for a declared subset of Fury.
//! The priority list is a function of resource and aura state. One row
//! integrates all outcomes for that state, including conditional resource
//! waste. The deterministic solver propagates probability mass. The
//! opt-in hybrid method samples only the joint successor.
mod blast;
mod bleed;
mod blood;
pub mod hybrid;

/// One preparation mode per immutable damage table. The live solver
/// owns all timing decisions, including the AP window.
#[derive(Clone, Copy, PartialEq, Eq)]
enum TableMode {
    Fixed,
    Live,
    BloodFury,
}

impl TableMode {
    fn normal(variable: bool) -> Self {
        if variable {
            Self::Live
        } else {
            Self::Fixed
        }
    }
}
mod power;
mod power_age;
mod priority_fold;
mod projection;
mod rend;
mod stacks;
mod storm;
mod strike_damage;
mod thunder_clock;
mod variants;
mod windows;
mod wounds;
mod wrath;
use super::{
    analytical::{Failure, StrikeTerms},
    auto_attacks::Active,
    burst::BurstOfPower,
    dominance::Dominance,
    equipped::ItemStats,
    execute::{Execute, ExecuteState},
    executioner::{ExecutionerRates, StackTerms},
    priority::{Action, Branch, Conditions, Priority},
    rage::{Rage, RageRules},
    rampage::Rampage,
    sudden_death::{Age, Branch as DeathBranch, Renewal},
    thunder::{LightningStrike, ThunderBlast, ThunderClap, ThunderState},
    weapon_window::{Arrivals, WeaponWindow},
    whirlwind::{Whirlwind, WhirlwindState},
    Fury, Strike,
};
use crate::{
    armor::Armor,
    markov::{self, Outcome},
    spell,
    stock::Weapon,
    Error, Ms,
};
pub use power::PowerRates;
pub use strike_damage::{StrikeBonuses, StrikeDamage};
pub use variants::{ThaneBonuses, ThaneDamage};
pub use windows::BerserkerRates;

/// A single, stationary target phase. The shorthand Armor input
/// selects full health, where Execute requires a proc.
#[derive(Clone, Copy, Debug)]
pub struct Target {
    pub armor: Armor,
    pub health_pct: f64,
}
impl From<Armor> for Target {
    fn from(armor: Armor) -> Self {
        Self {
            armor,
            health_pct: 100.,
        }
    }
}

#[derive(Clone, Debug)]
pub struct RotationRates {
    pub power: PowerRates,
    pub berserker: BerserkerRates,
    /// Seconds of gross cooldown reduction per wall second, before clipping.
    pub anger_reduction_per_second: f64,
    /// Unused credit plus time to the next decision after readiness.
    pub anger_excess_per_second: f64,
    /// Stored base rows. A conditional proc may add channels to each row.
    pub states: usize,
    pub transitions: usize,
    pub residual: f64,
    pub dps: f64,
    pub recklessness_per_second: f64,
    /// Manual casts, including casts that extend a live background aura.
    pub avatar_per_second: f64,
    /// Successful background checks. Two bolts can supply two grants.
    pub avatar_procs_per_second: f64,
    pub avatar_extensions_per_second: f64,
    pub recklessness_uptime: f64,
    pub avatar_uptime: f64,
    pub overlap: f64,
    /// Included in generated and wasted respectively.
    pub activation_rage_per_second: f64,
    pub activation_waste_per_second: f64,
    pub bloodbath_dps: f64,
    pub bloodbath_per_second: f64,
    pub crushing_blow_dps: f64,
    pub crushing_blow_per_second: f64,
    pub gushing_dps: f64,
    pub gushing_per_second: f64,
    pub gushing_effective_ticks_per_second: f64,
    pub gushing_uptime: f64,
    pub rend_dps: f64,
    pub rend_uptime: f64,
    pub rend_applications_per_second: f64,
    pub rend_effective_ticks_per_second: f64,
    pub wounds_dps: f64,
    pub wounds_ticks_per_second: f64,
    pub wounds_effective_ticks_per_second: f64,
    pub wounds_uptime: f64,
    pub bloodbath_dot_dps: f64,
    pub bloodbath_ticks_per_second: f64,
    /// Total grants, counting both triggers if they coincide.
    pub sudden_death_per_second: f64,
    pub sudden_death_rppm_per_second: f64,
    pub imminent_demise_per_second: f64,
    pub sudden_death_consumed_per_second: f64,
    pub sudden_death_uptime: f64,
    pub sudden_death_attempts_per_second: f64,
    pub executioner: Option<ExecutionerRates>,
    pub execute_dps: f64,
    pub execute_per_second: f64,
    pub execute_spend: f64,
    pub slayer_dps: f64,
    pub slayer_per_second: f64,
    pub weapon_dps: f64,
    pub bloodthirst_dps: f64,
    pub raging_blow_dps: f64,
    pub rampage_dps: f64,
    pub whirlwind_dps: f64,
    pub odyn_dps: f64,
    pub odyn_dot_dps: f64,
    pub odyn_per_second: f64,
    pub odyn_ticks_per_second: f64,
    pub odyn_rage_per_second: f64,
    pub blast_dps: f64,
    pub blast_per_second: f64,
    pub blast_uptime: f64,
    /// Includes charges wasted at the cap and Snap Induction grants.
    pub blast_granted_per_second: f64,
    pub blast_wasted_per_second: f64,
    pub blast_expired_per_second: f64,
    /// Also counted in the total Lightning Strike rate.
    pub blast_lightning_per_second: f64,
    pub clap_dps: f64,
    pub lightning_dps: f64,
    pub clap_per_second: f64,
    /// Idle fraction solely due to the next grid point after Thunder readiness.
    pub thunder_wait_rounding: f64,
    pub lightning_per_second: f64,
    pub bloodthirst_per_second: f64,
    pub raging_blow_per_second: f64,
    pub rampage_per_second: f64,
    pub whirlwind_per_second: f64,
    pub enrage_uptime: f64,
    pub idle_fraction: f64,
    pub generated: f64,
    pub spent: f64,
    pub refunded: f64,
    pub wasted: f64,
}

impl From<markov::Error> for Failure {
    fn from(value: markov::Error) -> Self {
        Self::Chain(value)
    }
}

/// Linear probability projection onto a rage grid. The last interval can
/// be shorter than the others when the resource cap is off the grid.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Grid {
    Exact,
    One,
    Two,
    Five,
    /// Five-point spacing with extra knots directly on either side of
    /// active cost thresholds and both APL comparisons with 100.
    Thresholds,
}
/// One weapon bin integrates over the entire swing period independently.
/// Multiple bins keep phase and rage correlated across decisions, requiring
/// synchronized equal-speed hands. The choice is explicit and deterministic.
#[derive(Clone, Copy, Debug)]
pub struct Resolution {
    pub rage: Grid,
    pub weapon_bins: u8,
}
impl From<Grid> for Resolution {
    fn from(rage: Grid) -> Self {
        Self {
            rage,
            weapon_bins: 1,
        }
    }
}
impl Grid {
    fn uniform(self, rage: Rage, cap: Rage) -> Result<[(Rage, f64); 2], Error> {
        let step = match self {
            Self::Exact => return Ok([(rage, 1.), (rage, 0.)]),
            Self::One => 1.,
            Self::Two => 2.,
            Self::Five => 5.,
            Self::Thresholds => return Err(Error::Entry),
        };
        let x = rage.points() / step;
        let lo = x.floor() * step;
        let hi = x.ceil() * step;
        // E.g. 135.5 at the Gnome cap 136 must split evenly between
        // 135 and 136. Clipping a 135/140 mixture would lose rage.
        let (end, upper) = if hi > cap.points() {
            (cap, (rage.points() - lo) / (cap.points() - lo))
        } else {
            (Rage::from_points(hi)?, x.fract())
        };
        Ok([(Rage::from_points(lo)?, 1. - upper), (end, upper)])
    }
}

#[derive(Hash, Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord)]
struct State {
    // Only the first Bloodthirst or its replacement on a fresh target.
    fresh_meat: bool,
    sd: Age,
    blood: blood::Auras,
    wrath_age: u16,
    blast: stacks::Stacks,
    power: stacks::Stacks,
    // Number of credited extensions in the active manual window.
    extensions: u8,
    storm: storm::Reserve,
    // Remaining fixed cooldown in thirds of a microsecond. The same
    // value determines the four ticks without a separate state axis.
    odyn: u32,
    // Both Raging Blow and Crushing Blow consume the same aura. Its
    // maximum reachable stack count on Fury is one. Time is in thirds of μs.
    opportunist: u32,
    weapon_phase: u8,
    rage: Rage,
    // Cooldowns in base unhasted ms, fixed aura durations in real microseconds.
    bt: Ms,
    clap: thunder_clock::Remaining,
    execute: Ms,
    debt: Ms,
    // Ceil to the first inactive whole microsecond. Retain the excess
    // thirds for Thane ticks on either side of the exact deadline.
    enrage_pad: u8,
    enrage: u64,
    hack: u32,
}

impl State {
    fn enrage_thirds(&self) -> u64 {
        3 * self.enrage - u64::from(self.enrage_pad)
    }
}

struct Model {
    // Variable horizons have their own contact, bleed and cooldown deadlines.
    variable: bool,
    odyn: Option<storm::odyn::Cast>,
    power: Option<BurstOfPower>,
    cold: Option<super::cold_steel::ColdSteel>,
    blood: blood::Terms,
    executioners_wrath: Option<wrath::Wrath>,
    fold_blast_age: bool,
    fold_power_age: bool,
    stable_thunder_clock: bool,
    bleed: Option<super::bloodbath::Bleed>,
    thunder_rend: Option<super::bloodbath::Bleed>,
    wounds: Option<super::bloodbath::Bleed>,
    replaced: bool,
    recklessness: bool,
    avatar: bool,
    capacitance: bool,
    rampage_delay: [u64; 4],
    sd: Option<Renewal>,
    execute_health: bool,
    policy: &'static Priority,
    grid: projection::Projection,
    weapon_bins: u8,
    strikes: StrikeTerms,
    autos: WeaponWindow,
    rage: RageRules,
    rampage: Rampage,
    cost: Rage,
    whirlwind: [Whirlwind; 2],
    ww_delay: [u64; 6],
    bt_gain: Rage,
    rb_gain: Rage,
    wrath: bool,
    physical: f64,
    thunder_clock: thunder_clock::Clock,
    clap: Option<[ThunderClap; 2]>,
    blast: Option<[ThunderBlast; 2]>,
    execute: Option<[Execute; 2]>,
    lightning: [LightningStrike; 2],
    conductive: Option<[f64; 2]>,
}

#[derive(Clone, Copy, Default)]
struct Effect {
    blood_crit: bool,
    reset_blow: bool,
    probability: f64,
    damage: f64,
    enrage_pad: u8,
    enrage: u64,
    debt: Ms,
    hack: u32,
    returned: Rage,
    bonus_gain: Rage,
    lightning_damage: f64,
    bolts: u8,
}

#[derive(Clone, Copy)]
struct Finite {
    // When a PRD split needs the chosen action before visiting the row.
    selected: Option<Action>,
    cold_locked: bool,
    // Foreground lock (base milliseconds) and joint rage of guaranteed ticks.
    hold: Option<(Ms, Rage)>,
    wake_in: Ms,
    hands: Option<Arrivals>,
}

impl Effect {
    fn enrage_thirds(self) -> u64 {
        3 * self.enrage - u64::from(self.enrage_pad)
    }

    fn swing_enrage(self) -> u64 {
        self.enrage - u64::from(self.enrage_pad == 2)
    }

    fn enrage_after(self, length: u64) -> (u64, u8) {
        let left = self.enrage_thirds().saturating_sub(length);
        let ceil = left.div_ceil(3);
        (ceil, (3 * ceil - left) as u8)
    }
}

// Name every reward in one layout so extending the state law cannot
// silently move the damage or count for another ability.
#[derive(Clone, Copy)]
enum Reward {
    WeaponDps,
    BloodthirstDps,
    RagingBlowDps,
    RampageDps,
    WhirlwindDps,
    BloodthirstPerSecond,
    RagingBlowPerSecond,
    RampagePerSecond,
    WhirlwindPerSecond,
    EnrageUptime,
    IdleFraction,
    ThunderWaitRounding,
    AvatarExtensions,
    StormProcs,
    StormStarted,
    ExtendedAvatarTime,
    ReckAvatarOverlap,
    Generated,
    Spent,
    Refunded,
    Wasted,
    ClapDps,
    ClapPerSecond,
    LightningDps,
    LightningPerSecond,
    ExecuteDps,
    ExecutePerSecond,
    ExecuteSpend,
    SuddenDeath,
    SuddenDeathConsumed,
    SuddenDeathAttempts,
    SuddenDeathUptime,
    ActivationRage,
    ActivationWaste,
    BloodbathDps,
    CrushingBlowDps,
    BloodbathPerSecond,
    CrushingBlowPerSecond,
    BlastDps,
    BlastPerSecond,
    BlastUptime,
    BlastGranted,
    BlastWasted,
    BlastExpired,
    BlastLightningPerSecond,
    ConductiveDps,
    ExtraBoltDps,
    ConductiveExtraBoltDps,
    PowerGrants,
    PowerConsumed,
    PowerWasted,
    PowerExpired,
    PowerUptime,
    PowerRage,
    RampageReck,
    Gushing,
    OdynDps,
    OdynDot,
    OdynCasts,
    OdynTicks,
    OdynRage,
    Count,
}
const TERMS: usize = Reward::Count as usize;

// A finite observer can supply the Odyn clock and rewards it has already priced.
type OdynInterval = (u32, [f64; 2]);

enum Destinations<'a> {
    All(&'a mut Vec<Outcome<State, TERMS>>),
    Sample(f64, &'a mut hybrid::Draw),
}

impl Model {
    fn elapsed(&self, ms: Ms) -> u64 {
        let t = &self.strikes;
        (ms * t.gcd_us + t.gcd_ms / 2) / t.gcd_ms
    }

    fn thunder_ready(&self, s: State) -> bool {
        if s.blast.count > 0 {
            self.blast.as_ref().is_some_and(|b| s.rage >= b[0].cost)
        } else {
            self.clap.as_ref().is_some_and(|c| s.rage >= c[0].cost)
        }
    }

    fn choose(&self, s: State) -> Result<Option<Action>, Failure> {
        self.choose_in_window(s, None)
    }

    fn choose_in_window(
        &self,
        s: State,
        expiry: Option<(&Self, u64)>,
    ) -> Result<Option<Action>, Failure> {
        self.choose_at(s, expiry, None, f64::MAX)
    }

    fn choose_at(
        &self,
        s: State,
        expiry: Option<(&Self, u64)>,
        blade_cooldown: Option<u64>,
        target_time_to_die: f64,
    ) -> Result<Option<Action>, Failure> {
        self.choose_timed(
            s,
            expiry,
            blade_cooldown,
            target_time_to_die,
            self.strikes.gcd_us,
            0,
            None,
        )
    }

    fn choose_timed(
        &self,
        s: State,
        expiry: Option<(&Self, u64)>,
        blade_cooldown: Option<u64>,
        target_time_to_die: f64,
        gcd_us: u64,
        blade_tolerance: u64,
        // Actual shared cooldown and buff remainder in thirds of a μs.
        thunder: Option<(u64, u32)>,
    ) -> Result<Option<Action>, Failure> {
        // APL 89,93 distinguish only down, under two seconds and at
        // least two seconds left. The latter is the interior of a band.
        let avatar_remains = if thunder.is_some() {
            f64::from(s.storm.0) / 3e6
        } else if !self.avatar {
            0.
        } else {
            expiry
                .filter(|(m, _)| !m.avatar)
                .map_or(2., |(_, us)| us as f64 / 1e6)
        };
        let clap_ready = thunder.map_or_else(|| s.clap.ready(), |(t, _)| t <= blade_tolerance);
        let t = &self.strikes;
        self.policy
            .choose(
                Conditions {
                    gcd: gcd_us as f64 / 1e6,
                    rage: s.rage.points(),
                    enrage_remains: s.enrage_thirds() as f64 / 3e6,
                    hack_and_slash: s.hack > 0,
                    sudden_death: s.sd.stacks > 0,
                    wrath_and_fury: self.wrath,
                    deep_wounds: self.wounds.is_some(),
                    recklessness: self.recklessness,
                    // An unlearned spell still has an unstarted cooldown in APL 50.
                    bladestorm_ready: blade_cooldown.unwrap_or(0) == 0,
                    target_time_to_die,
                    avatar_remains,
                    thunder_blast_stacks: s.blast.count,
                    thunder_blast_remains: thunder.map_or_else(
                        || self.blast_remains(s.blast),
                        |(_, left)| f64::from(left) / 3e6,
                    ),
                    ..Default::default()
                },
                |a| match a {
                    Action::Bloodthirst => !self.replaced && s.bt == 0,
                    Action::Bloodbath => self.replaced && s.bt == 0,
                    Action::RagingBlow => !self.replaced && s.debt <= t.ready_debt,
                    Action::CrushingBlow => self.replaced && s.debt <= t.ready_debt,
                    Action::Rampage => s.rage >= self.cost,
                    Action::Whirlwind => true,
                    // The APL predicate above still requires actual readiness.
                    Action::Bladestorm => blade_cooldown.is_some_and(|t| t <= blade_tolerance),
                    Action::OdynsFury => self.odyn.is_some() && s.odyn == 0,
                    Action::Execute => {
                        (self.execute_health || s.sd.stacks > 0)
                            && s.execute == 0
                            && self.execute.is_some_and(|e| s.rage >= e[0].minimum_cost)
                    }
                    Action::ThunderClap => {
                        s.blast.count == 0 && clap_ready && self.thunder_ready(s)
                    }
                    Action::ThunderBlast => {
                        s.blast.count > 0 && clap_ready && self.thunder_ready(s)
                    }
                    _ => false,
                },
            )
            .map_err(Failure::Priority)
    }

    fn effects(
        &self,
        s: State,
        action: Option<Action>,
        expiry: Option<(&Self, u64)>,
    ) -> Result<[Effect; 4], Failure> {
        let terms_at = |delay| {
            expiry
                .filter(|(_, us)| delay >= *us)
                .map_or(self, |(model, _)| model)
        };
        self.effects_at(s, action, terms_at)
    }

    fn effects_at<'a>(
        &self,
        s: State,
        action: Option<Action>,
        terms_at: impl Fn(u64) -> &'a Self,
    ) -> Result<[Effect; 4], Failure> {
        self.effects_through(s, action, terms_at, |_| true)
    }

    /// Keep a cast's joint effect law intact. Only delayed impacts can
    /// be lost to a terminal cut. Full decisions retain every impact.
    fn effects_through<'a>(
        &self,
        s: State,
        action: Option<Action>,
        terms_at: impl Fn(u64) -> &'a Self,
        lands: impl Fn(u64) -> bool,
    ) -> Result<[Effect; 4], Failure> {
        let t = &self.strikes;
        let up = usize::from(s.enrage > 0);
        let same = Effect {
            probability: 1.,
            enrage_pad: s.enrage_pad,
            enrage: s.enrage,
            debt: s.debt,
            hack: s.hack,
            ..Default::default()
        };
        let mut effects = [Effect::default(); 4];
        match action {
            Some(Action::Bloodthirst | Action::Bloodbath) => {
                let chance = if s.fresh_meat { 1. } else { t.enrage };
                for (i, e) in effects.iter_mut().enumerate() {
                    let crit = i & 1;
                    let proc = i & 2 != 0;
                    let active = if proc { t.duration_us } else { s.enrage };
                    *e = Effect {
                        probability: (if crit == 1 { t.bt_crit } else { 1. - t.bt_crit })
                            * if proc { chance } else { 1. - chance },
                        blood_crit: crit == 1,
                        damage: t.bt_hit[up]
                            * self.blood.bloodthirst(s.blood)
                            * if crit == 1 { t.bt_critical_factor } else { 1. },
                        enrage_pad: if proc { 0 } else { s.enrage_pad },
                        enrage: if active > 0 {
                            active + t.extension_us[crit]
                        } else {
                            0
                        },
                        ..same
                    };
                }
            }
            Some(Action::RagingBlow | Action::CrushingBlow) => {
                let damage = t.rb_mean[up]
                    * if s.opportunist > 0 {
                        t.opportunist_factor
                    } else {
                        1.
                    }
                    * self.blood.raging_blow(s.blood)
                    * self.lightning[up].raging_blow_multiplier
                    * if s.hack > 0 {
                        self.rampage.hack_multiplier
                    } else {
                        1.
                    };
                effects[0] = Effect {
                    probability: t.refund[up],
                    reset_blow: true,
                    damage,
                    hack: 0,
                    ..same
                };
                effects[1] = Effect {
                    probability: 1. - t.refund[up],
                    debt: s.debt + t.recharge,
                    damage,
                    hack: 0,
                    ..same
                };
            }
            Some(Action::Rampage) => {
                let damage = self
                    .rampage_delay
                    .iter()
                    .enumerate()
                    .filter(|&(_, &delay)| lands(delay))
                    .map(|(i, &delay)| {
                        let bonus = self
                            .executioners_wrath
                            .map_or(1., |w| w.factor(self.elapsed(s.wrath_age.into()), delay));
                        terms_at(delay).rampage.damage[i] * bonus
                    })
                    .sum();
                for (e, outcome) in effects.iter_mut().zip(self.rampage.outcomes()) {
                    *e = Effect {
                        probability: outcome.probability,
                        blood_crit: false,
                        reset_blow: false,
                        damage,
                        enrage_pad: 0,
                        enrage: 1000 * self.rampage.enrage_ms,
                        returned: Rage::from_points(outcome.refund)?,
                        bonus_gain: Rage::default(),
                        lightning_damage: 0.,
                        bolts: 0,
                        debt: s
                            .debt
                            .saturating_sub(u64::from(outcome.restored_charges) * t.recharge),
                        hack: if outcome.hack_and_slash {
                            1000 * self.rampage.hack_buff_ms as u32
                        } else {
                            s.hack
                        },
                    };
                }
            }
            Some(Action::OdynsFury) => {
                let cast = self.odyn.ok_or(Error::Entry)?;
                let mut damage = 0.;
                for (i, delay) in cast.offsets.into_iter().enumerate() {
                    if lands(delay) {
                        damage += terms_at(delay).odyn.ok_or(Error::Entry)?.spell.hits[i];
                    }
                }
                effects[0] = Effect {
                    damage,
                    enrage: t.duration_us,
                    enrage_pad: 0,
                    ..same
                };
            }
            Some(Action::Whirlwind) => {
                // Later hand pairs can land outside the remaining Enrage window.
                let damage = self
                    .ww_delay
                    .iter()
                    .enumerate()
                    .filter(|&(_, &delay)| lands(delay))
                    .map(|(i, &delay)| {
                        terms_at(delay).whirlwind[usize::from(s.enrage > delay)].damage[i]
                    })
                    .sum();
                effects[0] = Effect { damage, ..same };
            }
            Some(Action::Execute) => {
                effects[0] = Effect {
                    damage: self.execute.ok_or(Error::Entry)?[up].expected_damage(),
                    ..same
                };
            }
            Some(Action::ThunderClap) => {
                let clap = self.clap.ok_or(Error::Entry)?[up];
                effects[0] = Effect {
                    damage: clap.damage,
                    ..same
                };
            }
            Some(Action::ThunderBlast) => {
                let b = self.blast.as_ref().ok_or(Error::Entry)?[up];
                // Flashing Skies adds a guaranteed bolt to the ordinary
                // chance. The second bolt can also grant Thorim's rage.
                effects[0] = Effect {
                    damage: b.damage,
                    bonus_gain: if b.forced_lightning {
                        b.lightning.rage
                    } else {
                        Rage::default()
                    },
                    lightning_damage: if b.forced_lightning {
                        b.lightning.damage
                    } else {
                        0.
                    },
                    bolts: u8::from(b.forced_lightning),
                    ..same
                };
            }
            Some(Action::Bladestorm | Action::StormBolt) | None => effects[0] = same,
            _ => return Err(Error::Entry.into()),
        }
        // A single Lightning check on the parent. Its rage, if any, belongs
        // only to the same conditional branch as the unmitigated damage.
        if matches!(
            action,
            Some(
                Action::RagingBlow
                    | Action::CrushingBlow
                    | Action::ThunderClap
                    | Action::ThunderBlast
                    | Action::Execute
            )
        ) {
            let proc = self.lightning[up];
            if proc.chance > 0. {
                for i in 0..2 {
                    let e = effects[i];
                    effects[i + 2] = Effect {
                        probability: e.probability * proc.chance,
                        bonus_gain: Rage::from_points(e.bonus_gain.points() + proc.rage.points())?,
                        lightning_damage: e.lightning_damage + proc.damage,
                        bolts: e.bolts + 1,
                        ..e
                    };
                    effects[i].probability *= 1. - proc.chance;
                }
            }
        }
        Ok(effects)
    }

    /// Without Imminent Demise neither Executioner
    /// nor Dominance affects the next decision. Keep the exact joint
    /// PRD law and add the conditional Execute damage exactly once.
    fn slayer(
        &self,
        balance: &markov::rates::Balance<State, TERMS>,
        proc: [Dominance; 2],
        stacks: Option<StackTerms>,
    ) -> Result<(markov::conditional::Additional, Option<ExecutionerRates>), Failure> {
        use Action::*;
        let actions = [Bloodthirst, RagingBlow, Rampage, Whirlwind, Execute];
        let gcd = self.strikes.hasted_gcd_ms;
        let kernels = actions
            .map(|a| proc[0].kernel(a, gcd))
            .into_iter()
            .collect::<Result<Vec<_>, _>>()?;
        let joint = balance.joint(&kernels, |s| -> Result<_, Failure> {
            let action = self.choose(s)?.ok_or(Error::Entry)?;
            let index = actions
                .iter()
                .position(|&a| a == action)
                .ok_or(Error::Entry)?;
            let up = s.enrage > 0 || action == Rampage;
            Ok((index, self.physical * proc[usize::from(up)].damage))
        })?;
        let executioner = if let Some(stacks) = stacks {
            let rows = balance
                .states
                .iter()
                .map(|&s| -> Result<_, Failure> {
                    Ok((self.choose(s)?.ok_or(Error::Entry)?, s.enrage > 0))
                })
                .collect::<Result<Vec<_>, _>>()?;
            Some(stacks.rates(
                &joint,
                &rows,
                self.strikes.gcd_us,
                proc[0].rampage_delay_ms * 1000,
                self.physical,
            )?)
        } else {
            None
        };
        Ok((joint.rates, executioner))
    }

    /// An extra Sudden Death stack every third Slayer's Strike feeds back
    /// into the policy. Retain the full resource and timer state for the
    /// action law. Project only the PRD and modulo counters onto groups
    /// with the same action, Enrage, incoming stacks and Execute readiness.
    fn demise(
        &self,
        proc: [Dominance; 2],
        stacks: StackTerms,
    ) -> Result<(markov::rates::Rates<TERMS>, f64, f64, ExecutionerRates), Failure> {
        use Action::*;
        let actions = [Bloodthirst, RagingBlow, Rampage, Whirlwind, Execute];
        let gcd = self.strikes.gcd_us;
        let kernels = actions
            .map(|a| proc[0].kernel(a, self.strikes.hasted_gcd_ms))
            .into_iter()
            .collect::<Result<Vec<_>, _>>()?;
        let delay = proc[0].rampage_delay_ms * 1000;
        let cost = self.execute.ok_or(Error::Entry)?[0].minimum_cost;
        let projection = markov::feedback::project::<3, _, _, _, _, Failure>(
            State::default(),
            &kernels,
            |s| {
                let a = self.choose(s)?.ok_or(Error::Entry)?;
                let k = actions.iter().position(|&x| x == a).ok_or(Error::Entry)?;
                Ok((
                    (a, s.enrage > 0, s.sd.stacks, s.execute == 0, s.rage >= cost),
                    k,
                ))
            },
            |s, forced| self.row(s, forced.then_some(delay)),
        )?;
        let rows = projection
            .labels
            .iter()
            .map(|&(a, up, ..)| (a, up))
            .collect::<Vec<_>>();
        let executioner = stacks.marked_rates(&projection, &rows, gcd, delay, self.physical)?;
        let damage = rows
            .iter()
            .zip(&projection.hits)
            .map(|(&(a, up), p)| p * proc[usize::from(up || a == Rampage)].damage)
            .sum::<f64>()
            * self.physical
            / projection.mean_seconds;
        let events = projection.hits.iter().sum::<f64>() / projection.mean_seconds;
        if (events - 3. * projection.forced_per_second).abs() > 1e-10 {
            return Err(markov::Error::NonUniqueOrIllConditioned.into());
        }
        Ok((projection.rates, events, damage, executioner))
    }

    fn row(
        &self,
        s: State,
        demise_delay: Option<u64>,
    ) -> Result<Vec<Outcome<State, TERMS>>, Failure> {
        self.row_expiring(s, demise_delay, None, None)
    }
    fn row_expiring(
        &self,
        s: State,
        demise_delay: Option<u64>,
        expiry: Option<(&Self, u64)>,
        storm: Option<storm::Window<'_>>,
    ) -> Result<Vec<Outcome<State, TERMS>>, Failure> {
        self.row_observed(s, demise_delay, expiry, storm, |_, _, _| Ok(()))
    }

    fn row_observed(
        &self,
        s: State,
        demise_delay: Option<u64>,
        expiry: Option<(&Self, u64)>,
        storm: Option<storm::Window<'_>>,
        observe: impl FnOnce(Option<Action>, Ms, &[Effect; 4]) -> Result<(), Failure>,
    ) -> Result<Vec<Outcome<State, TERMS>>, Failure> {
        let mut row = Vec::with_capacity(16);
        self.visit_expiring(
            s,
            demise_delay,
            expiry,
            storm,
            None,
            |_, _| Ok(None),
            |action, ms, effects, _, _| {
                observe(action, ms, effects)?;
                Ok(std::ops::ControlFlow::Continue(None))
            },
            Destinations::All(&mut row),
        )?;
        Ok(row)
    }

    /// All outcomes share one interval and one actual cost before refunds.
    /// Return the exact cost so cooldowns never depend on a weighted sum.
    fn visit_expiring<'a>(
        &self,
        s: State,
        demise_delay: Option<u64>,
        expiry: Option<(&Self, u64)>,
        storm: Option<storm::Window<'_>>,
        // A finite window may interrupt an idle interval at the first
        // lattice point with a new action. None for stationary phases.
        finite: Option<Finite>,
        stacks: impl FnOnce(Option<Action>, Ms) -> Result<Option<storm::berserk::Frame<'a>>, Failure>,
        observe: impl FnOnce(
            Option<Action>,
            Ms,
            &[Effect; 4],
            Option<storm::berserk::Frame<'a>>,
            &[DeathBranch; 2],
        )
            -> Result<std::ops::ControlFlow<(), Option<OdynInterval>>, Failure>,
        mut destinations: Destinations<'_>,
    ) -> Result<(Ms, Rage), Failure> {
        let hold = finite.and_then(|f| f.hold);
        let action = match finite {
            Some(f) if f.selected.is_some() || hold.is_some() => f.selected,
            _ => self.choose_in_window(s, expiry)?,
        };
        // Certify the action and delay assumptions of blast::both_spent_before_expiry
        // over all reachable states, including the first after a manual reset.
        if self.fold_blast_age
            && s.blast.count > 0
            && s.clap.ready()
            && !matches!(action, Some(Action::ThunderBlast | Action::Rampage))
        {
            return Err(markov::Error::InvalidLaw.into());
        }
        if self.fold_power_age
            && s.power.count > 0
            && s.bt == 0
            && !matches!(
                action,
                Some(Action::ThunderBlast | Action::Rampage | Action::Bloodthirst)
            )
        {
            return Err(markov::Error::InvalidLaw.into());
        }
        // APL 89 sees the old deadline. sc_warrior.cpp:4036–4045
        // extends once per Blast, irrespective of how many bolts fire.
        // The extra duration exceeds one GCD, so this row cannot cross
        // the extended Avatar deadline. Recklessness can still expire.
        let extends = self.capacitance && self.avatar && action == Some(Action::ThunderBlast);
        let expiry = expiry.filter(|(other, _)| !extends || other.avatar);
        let t = &self.strikes;
        let zero = Rage::default();
        let (index, grant, spend) = match action {
            Some(Action::Bloodbath) => (
                Some((Reward::BloodbathDps, Reward::BloodbathPerSecond)),
                self.bt_gain,
                zero,
            ),
            Some(Action::CrushingBlow) => (
                Some((Reward::CrushingBlowDps, Reward::CrushingBlowPerSecond)),
                self.rb_gain,
                zero,
            ),
            Some(Action::Bloodthirst) => (
                Some((Reward::BloodthirstDps, Reward::BloodthirstPerSecond)),
                self.bt_gain,
                zero,
            ),
            Some(Action::RagingBlow) => (
                Some((Reward::RagingBlowDps, Reward::RagingBlowPerSecond)),
                self.rb_gain,
                zero,
            ),
            Some(Action::Rampage) => (
                Some((Reward::RampageDps, Reward::RampagePerSecond)),
                zero,
                self.cost,
            ),
            Some(Action::OdynsFury) => (
                Some((Reward::OdynDps, Reward::OdynCasts)),
                self.odyn.ok_or(Error::Entry)?.spell.rage,
                zero,
            ),
            Some(Action::Whirlwind) => (
                Some((Reward::WhirlwindDps, Reward::WhirlwindPerSecond)),
                self.whirlwind[0].rage,
                zero,
            ),
            Some(Action::Execute) => {
                let e = self.execute.ok_or(Error::Entry)?[0];
                (
                    Some((Reward::ExecuteDps, Reward::ExecutePerSecond)),
                    e.rage,
                    e.cost(s.rage).ok_or(Error::Stats)?,
                )
            }
            Some(Action::ThunderClap) => {
                let c = self.clap.ok_or(Error::Entry)?[0];
                (
                    Some((Reward::ClapDps, Reward::ClapPerSecond)),
                    c.rage,
                    c.cost,
                )
            }
            Some(Action::ThunderBlast) => {
                let b = self.blast.as_ref().ok_or(Error::Entry)?[0];
                (
                    Some((Reward::BlastDps, Reward::BlastPerSecond)),
                    b.rage,
                    b.cost,
                )
            }
            Some(Action::Bladestorm | Action::StormBolt) | None if hold.is_some() => {
                (None, hold.unwrap().1, zero)
            }
            None => (None, zero, zero),
            _ => return Err(Error::Entry.into()),
        };
        // In the restricted Thane list no filler may be legal. Compare again
        // at the first strike cooldown. A mid-gap auto grant can then be late.
        let clock = self
            .thunder_clock
            .interval(expiry.map(|(after, us)| (after.thunder_clock, us)));
        let clap = match action {
            Some(Action::ThunderClap | Action::ThunderBlast) => self.thunder_clock.full,
            _ => s.clap,
        };
        let execute = if action == Some(Action::Execute) {
            self.execute.ok_or(Error::Entry)?[0].base_cooldown_ms
        } else {
            s.execute
        };
        let (delta, wait_rounding) = if let Some((ms, _)) = hold {
            (ms, 0.)
        } else if index.is_none() {
            let mut strikes = s.bt.min(s.debt.saturating_sub(t.ready_debt));
            if (self.execute_health || s.sd.stacks > 0)
                && s.execute > 0
                && self.execute.is_some_and(|e| s.rage >= e[0].minimum_cost)
            {
                strikes = strikes.min(s.execute);
            }
            if let Some(wait) = finite.map(|f| f.wake_in).filter(|&t| t != 0) {
                strikes = strikes.min(wait);
            }
            if s.odyn != 0 {
                strikes = strikes.min(storm::odyn::Cast::wait(s.odyn, t.gcd_us, t.gcd_ms));
            }
            if !s.clap.ready() && self.thunder_ready(s) {
                clock.idle(s.clap, strikes)
            } else {
                (strikes, 0.)
            }
        } else {
            (t.gcd_ms, 0.)
        };
        let regular_clap = clock.advance(clap, delta);
        let micros = self.elapsed(delta);
        let duration = if storm.is_some() && self.clap.is_none() {
            (3 * delta / t.gcd_ms) * t.gcd_us
        } else {
            3 * micros
        };
        let avatar_left = expiry
            .filter(|(other, _)| !other.avatar)
            .map_or(u64::MAX, |(_, us)| us);
        let extensions =
            if storm.is_none() && self.capacitance && self.avatar && avatar_left >= micros {
                s.extensions
                    .checked_add(u8::from(extends))
                    .ok_or(Error::Overflow)?
            } else {
                0
            };
        let wrath_age = match self.executioners_wrath {
            Some(w) => w.advance(s.wrath_age, action == Some(Action::Execute), delta, |ms| {
                self.elapsed(ms)
            })?,
            None => 0,
        };
        let charges = self.charges(s, action, delta)?;
        let seconds = micros as f64 / 1e6;
        let strike = matches!(action, Some(Action::Bloodthirst | Action::Bloodbath));
        // A grant never resets a running cooldown. Consumption resets
        // the shared cooldown after the empowered hit resolves.
        let consume = self.power.filter(|_| strike && s.power.count != 0);
        let bt = if consume.is_some() {
            0
        } else if strike {
            3 * t.gcd_ms
        } else {
            s.bt
        };
        let death = match (self.sd, demise_delay) {
            (Some(sd), Some(delay)) => {
                let offset = if action == Some(Action::Rampage) {
                    delay
                } else {
                    0
                };
                sd.with_demise(s.sd, action, delta, offset)?
            }
            (Some(sd), None) => sd.row(s.sd, action, delta)?,
            (None, Some(_)) => return Err(Error::Entry.into()),
            (None, None) => [
                DeathBranch {
                    probability: 1.,
                    ..Default::default()
                },
                DeathBranch::default(),
            ],
        };
        let q = self.lightning[usize::from(s.enrage > 0)].avatar_chance;
        let reck = storm.and_then(|window| window.reck);
        // Strength changes impact damage only. Once the action and holding
        // time are known, share its conditional effects with both observers
        // and the physical successor law. The latter keeps the base caches.
        let frame = stacks(action, delta)?;
        let effects = match (frame, reck) {
            (Some(f), _) => f.effects(s, action, reck.map_or(0, |buff| buff.left))?,
            (None, Some(buff)) => self.effects_during_recklessness(s, action, buff)?,
            (None, None) => {
                // Impacts are at integer microseconds. The first unbuffed
                // impact is at ceil(deadline), even when the remaining
                // third of a microsecond rounds to zero for weapon motion.
                let impact = expiry.map(|(after, us)| {
                    if !after.avatar && s.storm.0 > 0 && storm.is_some_and(|w| w.prefix == 0) {
                        (after, u64::from(s.storm.0).div_ceil(3))
                    } else {
                        (after, us)
                    }
                });
                self.effects(s, action, impact)?
            }
        };
        // A periodic reward observes the parent once, before the fan-out
        // over bolts, rage, weapon phases, Power and Sudden Death.
        // A terminal reward has no successor. Avoid computing and
        // sampling outcomes that cannot influence another decision.
        let std::ops::ControlFlow::Continue(priced) =
            observe(action, delta, &effects, frame, &death)?
        else {
            return Ok((delta, spend));
        };
        // TickLaw integrates the same conditional outcomes once. No
        // independent proc draw and no armor reduction on periodic damage.
        let (odyn, [dot, ticks]) = if let Some(interval) = priced {
            interval
        } else if let Some(cast) = self.odyn {
            let source = storm.and_then(|w| w.odyn).ok_or(Error::Entry)?;
            cast.reward(
                self,
                s,
                action,
                &effects,
                source,
                frame,
                reck.map_or(0, |r| r.left),
                duration,
            )?
        } else {
            (0, [0.; 2])
        };
        for (mut effect, procs) in effects
            .into_iter()
            .filter(|e| e.probability != 0.)
            .flat_map(|effect| storm::split(effect, q))
        {
            // M70 sc_warrior.cpp:4994–5030,5162–5195. Both hands
            // snapshot the old aura. A reset on a buffed cast spends it
            // without a refresh. Restoring a charge via Rampage never grants it.
            let opportunist = if matches!(action, Some(Action::RagingBlow | Action::CrushingBlow)) {
                if effect.reset_blow && s.opportunist == 0 {
                    t.opportunist_thirds
                } else {
                    0
                }
            } else {
                s.opportunist
            };
            let opportunist = u64::from(opportunist).saturating_sub(duration) as u32;
            let blood = if finite.is_some() {
                self.blood
                    .advance_fixed(s.blood, action, effect.blood_crit, duration, t.gcd_us)?
            } else {
                self.blood
                    .advance(s.blood, action, effect.blood_crit, delta, |ms| {
                        self.elapsed(ms)
                    })?
            };
            if let Some(bonus) = consume {
                effect.damage *= bonus.direct_multiplier;
                effect.bonus_gain = bonus.bonus_rage;
            }
            // The very same critical result extends Enrage, refreshes
            // Ragedrinker and marks the bleed. Burst of Power can grant
            // additional rage on this same Bloodthirst (M70:2678-2701).
            let gushing = effect.blood_crit && self.cold.is_some();
            if let Some(cold) = self
                .cold
                .filter(|_| effect.blood_crit && !finite.is_some_and(|f| f.cold_locked))
            {
                effect.bonus_gain =
                    Rage::from_points(effect.bonus_gain.points() + cold.rage.points())?;
            }
            // Power and Avatar share the same bolt count. Splitting
            // their probabilities before resolving the bolts is invalid.
            let mut power = power::branches(
                self.power,
                s.power,
                consume.is_some(),
                effect.bolts,
                delta,
                |ms| self.elapsed(ms),
            )?;
            if self.fold_power_age {
                for branch in &mut power {
                    branch.next.age = 0;
                }
            }
            // Lightning schedules a zero-time background activation. All
            // parent and bolt rewards above use the original Avatar state.
            let (during, clap) = if procs > 0 {
                let active = storm.ok_or(Error::Entry)?.active;
                (
                    active,
                    active.thunder_clock.interval(None).advance(clap, delta),
                )
            } else {
                (self, regular_clap)
            };
            let reserve = match storm {
                Some(w) => w.remaining(s.storm, delta, procs, extends)?,
                None => storm::Reserve::default(),
            };
            let (enrage, enrage_pad) = effect.enrage_after(duration);
            let enraged = effect.enrage_thirds().min(duration) as f64 / 3e6;
            // A fixed-speed pull determines both swing deadlines from
            // elapsed time. Only their hit outcomes affect later decisions.
            let fixed = finite
                .and_then(|f| f.hands)
                .map(|hands| {
                    hands.terms(duration, effect.enrage_thirds(), |t| {
                        let avatar = procs > 0 || u64::from(s.storm.0) > t;
                        let table = if let Some(r) = reck.filter(|r| t >= r.left) {
                            if avatar {
                                r.up
                            } else {
                                r.plain
                            }
                        } else if avatar {
                            during
                        } else {
                            reck.map_or_else(|| expiry.map_or(self, |(down, _)| down), |r| r.down)
                        };
                        &table.autos
                    })
                })
                .transpose()?;
            let (autos, whole, parts) = if let Some((damage, _)) = fixed {
                (damage, None, Vec::new())
            } else if let Some(buff) = reck.filter(|buff| (buff.left + 1) / 3 < micros) {
                // A newly scheduled activation covers the entire interval.
                // White attack clocks use the same nearest microsecond as
                // the weapon phase and Enrage. Neither cut restarts a swing.
                let after = if during.avatar { buff.up } else { buff.plain };
                let (damage, law) = during.autos.split_buffs(
                    &after.autos,
                    &buff.down.autos,
                    micros,
                    effect.swing_enrage().min(micros),
                    [(buff.left + 1) / 3, avatar_left],
                    s.weapon_phase,
                    self.weapon_bins,
                )?;
                (damage, None, law)
            } else if let Some((after, us)) = expiry.filter(|(_, us)| *us < micros) {
                let (damage, law) = self.autos.split(
                    &after.autos,
                    micros,
                    effect.swing_enrage().min(micros),
                    us,
                    s.weapon_phase,
                    self.weapon_bins,
                )?;
                (damage, None, law)
            } else {
                let (damage, law) = during.autos.joint(
                    micros,
                    effect.swing_enrage().min(micros),
                    s.weapon_phase,
                    self.weapon_bins,
                )?;
                (damage, Some(law), Vec::new())
            };
            let law = whole.into_iter().flatten().chain(parts).chain(
                fixed
                    .into_iter()
                    .flat_map(|(_, hits)| hits)
                    .map(|(gain, p)| (gain, p, 0)),
            );
            let gain = Rage::from_points(
                grant.points() + effect.returned.points() + effect.bonus_gain.points(),
            )?;
            let balance = self
                .rage
                .balance(s.rage, spend, gain)?
                .ok_or(Error::Stats)?;
            let mut rewards = [0.; TERMS];
            rewards[Reward::Gushing as usize] = f64::from(gushing);
            rewards[Reward::OdynDot as usize] = dot;
            rewards[Reward::OdynTicks as usize] = ticks;
            if action == Some(Action::OdynsFury) {
                rewards[Reward::OdynRage as usize] = grant.points();
            }
            rewards[Reward::WeaponDps as usize] = autos * self.physical;
            if (self.capacitance || storm.is_some()) && during.avatar {
                rewards[Reward::StormProcs as usize] = f64::from(procs);
                rewards[Reward::StormStarted as usize] = f64::from(procs > 0);
                rewards[Reward::AvatarExtensions as usize] = f64::from(extends);
                rewards[Reward::ExtendedAvatarTime as usize] = avatar_left.min(micros) as f64 / 1e6;
                if let Some(buff) = reck {
                    let avatar = if procs > 0 {
                        u64::MAX
                    } else {
                        u64::from(s.storm.0)
                    };
                    let elapsed = (3 * delta / t.gcd_ms) * t.gcd_us;
                    rewards[Reward::ExtendedAvatarTime as usize] = avatar.min(elapsed) as f64 / 3e6;
                    rewards[Reward::ReckAvatarOverlap as usize] =
                        avatar.min(buff.left).min(elapsed) as f64 / 3e6;
                }
            }
            if let Some((damage, count)) = index {
                rewards[damage as usize] = if action == Some(Action::ThunderBlast) {
                    rewards[Reward::BlastLightningPerSecond as usize] = f64::from(effect.bolts);
                    effect.damage
                } else {
                    effect.damage * self.physical
                };
                rewards[count as usize] = 1.;
                rewards[Reward::LightningDps as usize] = effect.lightning_damage;
                rewards[Reward::LightningPerSecond as usize] = f64::from(effect.bolts);
                if let Some(conductive) = self.conductive {
                    // Evaluate the bonus at the instant of the parent strike.
                    // Crit, Enrage and Avatar can all be correlated with it.
                    let up = usize::from(s.enrage > 0);
                    rewards[Reward::ConductiveDps as usize] =
                        f64::from(effect.bolts) * conductive[up];
                    if action == Some(Action::ThunderBlast) {
                        rewards[Reward::ExtraBoltDps as usize] = self.lightning[up].damage;
                        rewards[Reward::ConductiveExtraBoltDps as usize] = conductive[up];
                    }
                }
            } else {
                rewards[Reward::IdleFraction as usize] = seconds;
                rewards[Reward::ThunderWaitRounding as usize] = wait_rounding;
            }
            rewards[Reward::EnrageUptime as usize] = enraged;
            rewards[Reward::Spent as usize] = spend.points();
            rewards[Reward::RampageReck as usize] =
                f64::from(self.recklessness && action == Some(Action::Rampage));
            if action == Some(Action::Execute) {
                rewards[Reward::ExecuteSpend as usize] = spend.points();
            }
            rewards[Reward::Refunded as usize] = effect.returned.points();
            rewards[Reward::PowerConsumed as usize] = f64::from(consume.is_some());
            rewards[Reward::PowerRage as usize] = consume.map_or(0., |b| b.bonus_rage.points());
            if let Destinations::Sample(_, draw) = &mut destinations {
                for [a, b] in [
                    death.map(|d| d.probability),
                    charges.map(|c| c.probability),
                    power.map(|x| x.probability),
                ] {
                    if !(0. ..=1.).contains(&a)
                        || !(0. ..=1.).contains(&b)
                        || (a + b - 1.).abs() > 1e-12
                    {
                        return Err(markov::Error::InvalidLaw.into());
                    }
                }
                rewards[Reward::SuddenDeath as usize] =
                    death.iter().filter(|d| d.proc).map(|d| d.probability).sum();
                rewards[Reward::PowerGrants as usize] = power
                    .iter()
                    .filter(|x| x.granted)
                    .map(|x| x.probability)
                    .sum();
                draw.pay(effect.probability, &rewards);
            }
            for (incoming, p, weapon_phase) in law {
                if p == 0. {
                    continue;
                }
                let total = self
                    .rage
                    .balance(balance.remaining, zero, incoming)?
                    .ok_or(Error::Stats)?;
                rewards[Reward::Generated as usize] =
                    incoming.points() + grant.points() + effect.bonus_gain.points();
                rewards[Reward::Wasted as usize] = balance.wasted.points() + total.wasted.points();
                let projected = self.grid.project(total.remaining);
                if ((self.fold_blast_age && s.blast.count > 0)
                    || (self.fold_power_age && s.power.count > 0))
                    && action == Some(Action::Rampage)
                    && projected
                        .iter()
                        .any(|&(rage, w)| w > 0. && rage >= self.cost)
                {
                    return Err(markov::Error::InvalidLaw.into());
                }
                let destination = |rage: Rage,
                                   outcome: &DeathBranch,
                                   b: &blast::Branch,
                                   power: &power::Branch| {
                    let mut next = State {
                        fresh_meat: s.fresh_meat && !strike,
                        power: power.next,
                        wrath_age,
                        blood,
                        sd: outcome.next,
                        blast: b.next,
                        extensions,
                        storm: reserve,
                        odyn,
                        opportunist,
                        weapon_phase,
                        rage,
                        bt: bt.saturating_sub(delta),
                        clap,
                        // Only a fixed high-health phase may erase
                        // this cooldown on consumption of the last stack.
                        // A falling target can enter Execute range first.
                        execute: if outcome.proc
                            || demise_delay.is_some()
                            || (finite.is_none()
                                && !self.execute_health
                                && outcome.next.stacks == 0)
                        {
                            0
                        } else {
                            execute.saturating_sub(delta)
                        },
                        debt: effect.debt.saturating_sub(delta),
                        enrage,
                        enrage_pad,
                        hack: effect
                            .hack
                            .saturating_sub(u32::try_from(micros).unwrap_or(u32::MAX)),
                    };
                    if self.stable_thunder_clock && self.fold_blast_age {
                        self.fold_priority(&mut next);
                    }
                    next
                };

                let row = match &mut destinations {
                    Destinations::All(row) => row,
                    Destinations::Sample(u, draw) => {
                        // For a fixed parent and swing, four two-way splits
                        // change the successor. None changes damage or rage
                        // earned in this row. Only the two proc counts need
                        // their conditional means in the hybrid output.
                        if let Some(mut t) = draw.group(
                            *u,
                            effect.probability * p,
                            rewards[Reward::Generated as usize],
                            rewards[Reward::Wasted as usize],
                        ) {
                            let rage = projected[t.pick(projected[0].1)].0;
                            let sd = &death[t.pick(death[0].probability)];
                            let blast = &charges[t.pick(charges[0].probability)];
                            let burst = &power[t.pick(power[0].probability)];
                            draw.gushing = gushing;
                            draw.consumed = sd.consumed;
                            draw.next = Some(destination(rage, sd, blast, burst));
                        }
                        continue;
                    }
                };
                for (rage, w) in projected {
                    if w == 0. {
                        continue;
                    }
                    for outcome in &death {
                        if outcome.probability == 0. {
                            continue;
                        }
                        rewards[Reward::SuddenDeath as usize] = f64::from(outcome.proc);
                        rewards[Reward::SuddenDeathAttempts as usize] = f64::from(outcome.attempt);
                        rewards[Reward::SuddenDeathConsumed as usize] = f64::from(outcome.consumed);
                        rewards[Reward::SuddenDeathUptime as usize] = outcome.active_seconds;
                        for b in &charges {
                            if b.probability == 0. {
                                continue;
                            }
                            rewards[Reward::BlastGranted as usize] = f64::from(b.granted);
                            rewards[Reward::BlastWasted as usize] = f64::from(b.wasted);
                            rewards[Reward::BlastExpired as usize] = f64::from(b.expired);
                            rewards[Reward::BlastUptime as usize] = b.seconds;
                            for power in power.iter().filter(|x| x.probability > 0.) {
                                power.write(&mut rewards);
                                let probability = effect.probability
                                    * p
                                    * w
                                    * outcome.probability
                                    * b.probability
                                    * power.probability;
                                row.push(Outcome {
                                    next: destination(rage, outcome, b, power),
                                    probability,
                                    seconds,
                                    rewards,
                                });
                            }
                        }
                    }
                }
            }
        }
        Ok((delta, spend))
    }
}

#[derive(Clone, Copy)]
struct RotationModes {
    branch: Branch,
    timed: bool,
    background_storm: bool,
    blast_selected: bool,
    capacitance: bool,
}

/// A branch selects its APL. Talents are never inferred from the list name.
/// This calculation deliberately rejects effects missing from the state law.
impl Fury {
    fn rotation_modes(&self, branch: Branch) -> RotationModes {
        RotationModes {
            branch,
            // M70:1778–1791,1831–1836. Background casts do not need
            // the manual talent, grant charges or reset Thunder Clap.
            background_storm: branch == Branch::Thane
                && [117400, 117402].iter().all(|id| self.entry(*id).is_some())
                && [112285, 112205, 117382]
                    .iter()
                    .all(|id| self.entry(*id).is_none()),
            timed: self.entry(112281).is_some() || self.entry(112285).is_some(),
            blast_selected: branch == Branch::Thane
                && [112205, 117400, 117382]
                    .iter()
                    .all(|id| self.entry(*id).is_some()),
            capacitance: self.entry(136068).is_some(),
        }
    }

    /// Selected entries rejected by the stationary talent guard in this
    /// particular build, in the same order used by rotation(). Passing
    /// this check does not validate gear, point budgets or solver limits.
    /// No talents are removed and no partial DPS is returned.
    pub fn unsupported_rotation_talents(&self, branch: Branch) -> impl Iterator<Item = u32> + '_ {
        self.rotation_blockers(self.rotation_modes(branch))
    }

    fn rotation_blockers(&self, modes: RotationModes) -> impl Iterator<Item = u32> + '_ {
        let RotationModes {
            branch,
            timed,
            background_storm,
            blast_selected,
            capacitance,
        } = modes;
        let unavailable = !background_storm && (!blast_selected || self.entry(112285).is_none());
        let first = [
            (unavailable && self.entry(117402).is_some()).then_some(117402),
            (unavailable && capacitance).then_some(136068),
        ];
        let rest = self.0.iter().filter_map(move |entry| {
            match entry.talent().entry {
                112182 | 112185 | 112209 | 112216 | 112233 | 112235 | 112240 | 112245 | 112248
                | 112255 | 112259 | 112261 | 112265 | 112266 | 112268 | 112272 | 112276
                | 112277 | 112279 | 112292 | 112296 | 112298 | 112299 | 112300 | 112301
                | 119112 | 134031 | 134033 | 134226 => (),
                // M70:5670–5677 limits Rampaging Ruin to secondary
                // targets. Meat Cleaver requires at least three. Carving
                // Blades instead multiplies single-target Whirlwind.
                112260 | 136452 | 137487 => (),
                // Vicious Contempt is a strict target-health modifier on
                // the direct strike only (sc_warrior.cpp:2661,2897).
                136448 | 136447 | 136454 | 136453 | 112270 => (),
                136451 if !timed && self.entry(117385).is_none() => (),
                112271 if !timed && !background_storm && self.entry(117385).is_none() => (),
                // Thane never uses Whirlwind. Without Crashing Thunder
                // and Thunder Clap this talent has no single-target source.
                137472
                    if (!timed && self.entry(117385).is_none())
                        || (branch == Branch::Thane
                            && (self.entry(112205).is_none() || self.entry(117413).is_none())) =>
                {
                    ()
                }
                // The strength stacks are passive marks on either cooldown
                // product. The rank also changes the base action law.
                137002..=137004
                    if (branch == Branch::Slayer || background_storm)
                        && self.entry(112281).is_some()
                        && self.entry(117411).is_none()
                        && self.berserker_rank().is_ok() =>
                {
                    ()
                }
                136735 if background_storm => (),
                134032 if background_storm && self.entry(112281).is_some() => (),
                134032
                    if branch == Branch::Slayer
                        && self.entry(112281).is_some()
                        && self.entry(117411).is_none() =>
                {
                    ()
                }
                119139 if self.entry(112281).is_some() => (),
                // On the Slayer list Recklessness does not interrupt the
                // regular GCD lattice of Sudden Death attempts. Its stacks,
                // ICD and previous attempt gap cross both cooldown boundaries.
                // Dominance and its Execute modifiers need a separate coupling.
                112281 if branch == Branch::Slayer && self.entry(117411).is_none() => (),
                112281 if background_storm => (),
                112281 | 112285
                    if branch == Branch::Thane
                        && !background_storm
                        && self.entry(117411).is_none()
                        && self.entry(112301).is_none() =>
                {
                    ()
                }
                117411 if branch == Branch::Slayer => (),
                117385
                    if branch == Branch::Slayer
                        && self.entry(117411).is_some()
                        && self.entry(112301).is_some()
                        && self.raw(117385, 1) == 3. =>
                {
                    ()
                }
                117381 | 136075 | 117398
                    if branch == Branch::Slayer && self.entry(117411).is_some() =>
                {
                    ()
                }
                112205 if branch == Branch::Thane => (),
                // Without Clap or Blast neither Surge nor Capacitance can fire.
                136070 if background_storm => (),
                136070
                    if branch == Branch::Thane
                        && [112205, 112285, 117400]
                            .iter()
                            .all(|id| self.entry(*id).is_some()) =>
                {
                    ()
                }
                136068 | 117402 => (), // Checked first, above.
                117404 if branch == Branch::Thane && self.entry(117400).is_some() => (),
                117382 if blast_selected => (),
                117394 if blast_selected && self.entry(118833).is_none() => (),
                118833
                    if blast_selected
                        && self.entry(112281).is_some()
                        && self.entry(117394).is_none() =>
                {
                    ()
                }
                // In this single-target law Ground Current has no secondary
                // targets, Storm Bolt is absent from Thane's priority list
                // and defensive effects cannot feed back into outgoing damage.
                117400 | 117413 | 117389 | 118834 | 117405 | 136069 | 117397 | 117414 | 117395
                | 118836 | 118835
                    if branch == Branch::Thane && self.entry(117400).is_some() =>
                {
                    ()
                }
                id if super::utility::neutral_in_control(id)
                    || super::utility::fury_defensive(id) =>
                {
                    ()
                }
                id if branch == Branch::Slayer
                    && self.entry(117411).is_some()
                    && super::utility::slayer_utility(id) =>
                {
                    ()
                }
                id if super::utility::inactive_on_list(
                    id,
                    self.entry(112182).is_some(),
                    self.entry(112284).is_some(),
                ) =>
                {
                    ()
                }
                id => return Some(id),
            }
            None
        });
        first.into_iter().flatten().chain(rest)
    }

    pub fn rotation(
        &self,
        branch: Branch,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        weapons: [&Weapon; 2],
        target: impl Into<Target>,
        resolution: impl Into<Resolution>,
    ) -> Result<RotationRates, Failure> {
        self.solve(
            branch,
            race,
            items,
            full_plate,
            weapons,
            target.into(),
            resolution.into(),
            None,
        )
        .map(|(rates, _)| rates)
    }

    // Both solvers must start from the same validated talents, attack
    // terms, priorities and holding times. No predictions enter this factory.
    fn model_factory<'a>(
        &'a self,
        branch: Branch,
        race: &'a str,
        items: &'a [ItemStats],
        full_plate: bool,
        weapons: [&'a Weapon; 2],
        target: Target,
        resolution: Resolution,
        with_conductivity: Option<&'a Fury>,
    ) -> Result<impl Fn(bool, bool, u8) -> Result<Model, Failure> + 'a, Failure> {
        self.model_factory_timed(
            branch,
            race,
            items,
            full_plate,
            weapons,
            target,
            resolution,
            with_conductivity,
            TableMode::Fixed,
        )
    }

    fn model_factory_timed<'a>(
        &'a self,
        branch: Branch,
        race: &'a str,
        items: &'a [ItemStats],
        full_plate: bool,
        weapons: [&'a Weapon; 2],
        target: Target,
        resolution: Resolution,
        with_conductivity: Option<&'a Fury>,
        mode: TableMode,
    ) -> Result<impl Fn(bool, bool, u8) -> Result<Model, Failure> + 'a, Failure> {
        // Temporary racials require a solver with a live buff clock.
        let racial = super::racial::RacialAction::for_race(race);
        let variable = mode != TableMode::Fixed;
        let boosted = mode == TableMode::BloodFury;
        if matches!(
            racial,
            super::racial::RacialAction::Fireblood | super::racial::RacialAction::AncestralCall
        ) || (boosted && racial != super::racial::RacialAction::BloodFury)
            || (!variable && racial != super::racial::RacialAction::None)
        {
            return Err(Error::Entry.into());
        }
        let Resolution {
            rage: grid,
            weapon_bins,
        } = resolution;
        if !(target.health_pct > 0. && target.health_pct <= 100.) {
            return Err(Error::Stats.into());
        }
        let modes = self.rotation_modes(branch);
        let RotationModes {
            blast_selected,
            capacitance,
            ..
        } = modes;
        if [112261, 112265, 112277]
            .iter()
            .any(|id| self.entry(*id).is_none())
        {
            return Err(Error::Entry.into());
        }
        let dps = weapons.map(|w| w.dps);

        let critical = self.racial_critical(race)?;
        Ok(move |recklessness, avatar, stacks| {
            let (stats, _) = self.precombat_window(race, items, full_plate, stacks, boosted)?;
            let bleed = if self.entry(119139).is_some() && self.entry(112281).is_some() {
                Some(self.bloodbath_bleed(race, &stats, dps, recklessness, avatar)?)
            } else {
                None
            };
            let replaced = bleed.is_some() && recklessness;
            let mut strikes = self.strike_terms_active(race, &stats, dps, recklessness, avatar)?;
            if target.health_pct < 35. && self.entry(136448).is_some() {
                let factor = 1. + self.raw(136448, 1) / 100.;
                strikes.bt_hit = strikes.bt_hit.map(|hit| hit * factor);
            }
            let hands = |enraged| {
                self.auto_attacks(
                    race,
                    &stats,
                    weapons,
                    Active {
                        enraged,
                        recklessness,
                        avatar,
                        berserker_stance: self.entry(112182).is_some(),
                        ..Default::default()
                    },
                )
            };
            // A variable horizon reads only the opening hand from this
            // fixed window. Its joint law compiles all later hands at
            // their actual speed, including Frenzied Enrage.
            let opening = hands(false)?;
            let autos = WeaponWindow::new(opening, if variable { opening } else { hands(true)? })?;
            // Stack snapshots only integrate damage at the original hand
            // phase. Cache successor probabilities on the transition law.
            let autos = if stacks == 0 {
                autos.with_gcd(strikes.gcd_us).with_bins(weapon_bins)?
            } else {
                autos
            };
            let rampage = self.rampage_terms(
                &stats,
                dps,
                critical,
                super::rampage::RampageState {
                    recklessness,
                    avatar,
                    ..Default::default()
                },
                true,
            )?;
            // The same eight-second Hack and Slash clock holds whole
            // microseconds on the lattice and thirds on a variable clock.
            // Bound both representations before narrowing in the hot path.
            if rampage.hack_buff_ms > u64::from(u32::MAX) / 3000 {
                return Err(Error::Overflow.into());
            }
            let mut rampage_delay = [0; 4];
            let parent = spell(184367).ok_or(Error::Entry)?;
            for (i, delay) in rampage_delay.iter_mut().enumerate() {
                *delay = u64::from(
                    parent
                        .effects
                        .iter()
                        .find(|e| e.index == i as u16 + 2)
                        .ok_or(Error::Entry)?
                        .delay_ms,
                ) * 1000;
            }
            // A successful Hack and Slash has finished its short ICD by the next GCD.
            if rampage.hack_icd_ms * 1000 > strikes.gcd_us {
                return Err(Error::Stats.into());
            }
            let ww = |enraged| {
                self.whirlwind(
                    &stats,
                    dps,
                    critical,
                    WhirlwindState {
                        recklessness,
                        avatar,
                        enraged,
                        ..Default::default()
                    },
                )
            };
            let rage = self.rage_rules_for(race, recklessness)?;
            let ww_terms = spell(190411).ok_or(Error::Entry)?.effects;
            let mut ww_delay = [0; 6];
            for (i, delay) in ww_delay.iter_mut().enumerate() {
                *delay = u64::from(ww_terms.get(i + 3).ok_or(Error::Entry)?.delay_ms) * 1000;
            }
            let thunder = |enraged| ThunderState {
                recklessness,
                avatar,
                enraged,
                ..Default::default()
            };
            let bolt = |active| self.lightning_strikes(&stats, dps, critical, thunder(active));
            // The stationary single-target Slayer list contains no Thunder Clap.
            let dynamic_thane = variable && branch == Branch::Thane;
            let clap = if (!variable || dynamic_thane) && self.entry(112205).is_some() {
                let cast = |active| self.thunder_clap(&stats, dps, critical, thunder(active));
                Some([cast(false)?, cast(true)?])
            } else {
                None
            };
            // M70:4067–4075. The replacement needs Clap and a stack.
            // Snap and manual Avatar can supply one without the BT driver.
            let manual_grant = dynamic_thane
                && clap.is_some()
                && ((self.entry(112285).is_some() && self.entry(117402).is_some())
                    || (self.entry(118833).is_some() && self.entry(112281).is_some()));
            let blast = if blast_selected || manual_grant {
                let cast = |active| self.variable_blast(&stats, dps, critical, thunder(active));
                Some([cast(false)?, cast(true)?])
            } else {
                None
            };
            let attack = |enraged| {
                self.execute(
                    &stats,
                    dps,
                    critical,
                    ExecuteState {
                        recklessness,
                        avatar,
                        enraged,
                        ..Default::default()
                    },
                )
            };
            let normal = attack(false)?;
            let sd = if self.entry(112301).is_some() {
                Some(
                    self.sudden_death(&stats)?
                        .renewal(strikes.gcd_ms, strikes.gcd_us)?,
                )
            } else {
                None
            };
            let execute_health = normal.target_ready(target.health_pct);
            let execute = if execute_health || sd.is_some() {
                Some([normal, attack(true)?])
            } else {
                None
            };
            let executioners_wrath = if normal.executioners_wrath_ms > 0 && execute.is_some() {
                // On the fixed lattice all hits must precede the next Execute refresh.
                if !variable && rampage_delay.into_iter().any(|d| d >= strikes.gcd_us) {
                    return Err(Failure::UnsupportedHaste);
                }
                Some(wrath::Wrath::new()?)
            } else {
                None
            };
            let cost = Rage::from_points(rampage.cost)?;
            let grid = projection::Projection::new(
                grid,
                rage.cap(),
                cost,
                execute.map(|e| [e[0].minimum_cost, e[0].maximum_cost]),
                clap.map(|c| c[0].cost),
            )?;
            let lightning = [bolt(false)?, bolt(true)?];
            let conductive = with_conductivity
                .map(|other| {
                    let amount = |up| {
                        let modified =
                            other.lightning_strikes(&stats, dps, critical, thunder(up))?;
                        variants::bolt_damage(lightning[usize::from(up)], modified)
                    };
                    Ok::<_, Error>([amount(false)?, amount(true)?])
                })
                .transpose()?;
            let power = self
                .entry(117404)
                .map(|_| self.burst_of_power(recklessness))
                .transpose()?;
            if let Some(b) = power {
                // Both the parents of Lightning Strike and the two
                // consumers take one GCD. Same-cast bolts share the ICD.
                let minimum = if variable { 750_000 } else { strikes.gcd_us };
                if 1000 * b.proc_icd_ms.max(b.consume_icd_ms) > minimum
                    || lightning
                        .iter()
                        .any(|bolt| bolt.burst_chance != b.proc_chance)
                {
                    return Err(Error::Entry.into());
                }
            }
            let cold = self
                .entry(112271)
                .map(|_| self.cold_steel(race, &stats, dps, recklessness, avatar))
                .transpose()?;
            // No Unhinged or other off-GCD attacks are admitted. The
            // shortest possible gap between two Bloodthirsts is one GCD.
            if cold.is_some_and(|c| c.icd_ms * 1000 > strikes.gcd_us) {
                return Err(Failure::UnsupportedHaste);
            }
            let odyn = self
                .entry(136735)
                .map(|_| {
                    let spell = self.odyn(race, &stats, dps, recklessness, avatar)?;
                    storm::odyn::Cast::new(spell, strikes.gcd_us)
                })
                .transpose()?;
            let mut model = Model {
                variable,
                odyn,
                cold,
                blood: blood::Terms::new(self, strikes.gcd_us)?,
                executioners_wrath,
                power,
                fold_blast_age: false,
                fold_power_age: false,
                stable_thunder_clock: self.entry(136070).is_none(),
                capacitance,
                thunder_clock: thunder_clock::Clock::new(&strikes, clap.as_ref(), blast.as_ref())?,
                bleed,
                thunder_rend: if dynamic_thane && clap.is_some_and(|c| c[0].applies_rend) {
                    Some(rend::active_terms(
                        self,
                        race,
                        &stats,
                        dps,
                        recklessness,
                        avatar,
                    )?)
                } else {
                    None
                },
                wounds: if normal.applies_deep_wounds {
                    Some(self.deep_wounds_bleed(race, &stats, dps, recklessness, avatar)?)
                } else {
                    None
                },
                replaced,
                recklessness,
                avatar,
                rampage_delay,
                sd,
                execute_health,
                execute,
                lightning,
                conductive,
                clap,
                blast,
                strikes,
                autos,
                rampage,
                cost,
                physical: target.armor.physical_factor()?,
                grid,
                weapon_bins,
                policy: Priority::shared(branch).map_err(Failure::Priority)?,
                bt_gain: rage.strike(if replaced {
                    Strike::Bloodbath
                } else {
                    Strike::Bloodthirst
                })?,
                rb_gain: rage.strike(if replaced {
                    Strike::CrushingBlow
                } else {
                    Strike::RagingBlow
                })?,
                rage,
                whirlwind: [ww(false)?, ww(true)?],
                ww_delay,
                wrath: self.entry(112255).is_some(),
            };
            model.fold_blast_age = !variable
                && model.cold.is_none()
                && model.wounds.is_none()
                && self.entry(137472).is_none()
                && (self.entry(112285).is_some() || power.is_some())
                && [112255, 112259, 117413]
                    .iter()
                    .all(|id| self.entry(*id).is_some())
                && [112276, 112281, 118834, 112301]
                    .iter()
                    .all(|id| self.entry(*id).is_none())
                && model.can_fold_blast_age();
            if !variable && power.is_some() && model.stable_thunder_clock {
                let manual = self
                    .entry(112285)
                    .map(|_| self.avatar_cooldown())
                    .transpose()?;
                model.fold_power_age = power_age::can_fold(&model, manual.map(|m| m.cooldown_ms));
            }
            Ok(model)
        })
    }

    fn solve(
        &self,
        branch: Branch,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        weapons: [&Weapon; 2],
        target: Target,
        resolution: Resolution,
        with_conductivity: Option<&Fury>,
    ) -> Result<(RotationRates, variants::Bolts), Failure> {
        let modes = self.rotation_modes(branch);
        if let Some(id) = self.rotation_blockers(modes).next() {
            return Err(Failure::UnsupportedTalent(id));
        }
        let prepare = self.model_factory(
            branch,
            race,
            items,
            full_plate,
            weapons,
            target,
            resolution,
            with_conductivity,
        )?;
        let stats = self.precombat(race, items, full_plate)?;
        let dps = weapons.map(|w| w.dps);

        let critical = self.racial_critical(race)?;
        let dominance = if self.entry(117411).is_some() {
            let terms = |enraged| {
                self.dominance(
                    &stats,
                    dps,
                    critical,
                    super::dominance::DominanceState {
                        enraged,
                        ..Default::default()
                    },
                )
            };
            Some([terms(false)?, terms(true)?])
        } else {
            None
        };
        let model = prepare(false, false, 0)?;
        let power = model.power;
        let blast_chance = model.blast.as_ref().map_or(0., |b| b[0].chance);
        let mut usage = windows::Usage::default();
        let mut wounds = markov::rolling::Rates::default();
        let mut rend = rend::Rates::default();
        let mut gushing = rend::Rates::default();
        let demise = self.entry(117385).is_some();
        let (r, slayer_per_second, slayer_dps, residual, executioner, forced) =
            if modes.background_storm && modes.timed {
                let phases = storm::Phases::timed(
                    model,
                    prepare(false, true, 0)?,
                    prepare(true, false, 0)?,
                    prepare(true, true, 0)?,
                    self.storm_duration_ms()?,
                    self.recklessness_cooldown()?,
                )?;
                let stacks = (self.berserker_rank()? > 0)
                    .then(|| storm::berserk::Table::new(&phases, &prepare))
                    .transpose()?;
                let (r, t) = phases.periodic(stacks.as_ref())?;
                usage = t;
                (r, 0., 0., 0., None, 0.)
            } else if modes.background_storm {
                let phases = storm::Phases::new(
                    model,
                    prepare(false, true, 0)?,
                    self.storm_duration_ms()?,
                    0,
                )?;
                let (r, periodic) = phases.stationary()?;
                wounds = periodic;
                usage.avatar_up = r.per_second[Reward::ExtendedAvatarTime as usize];
                (r, 0., 0., 0., None, 0.)
            } else if modes.timed {
                let (r, t) = windows::balance(self, branch, model, prepare)?;
                usage = t;
                (r, 0., 0., 0., None, 0.)
            } else if demise {
                let stacks = self.stack_terms(&stats, dps, critical)?;
                let (r, events, damage, stacks) =
                    model.demise(dominance.ok_or(Error::Entry)?, stacks)?;
                (r, events, damage, 0., Some(stacks), events / 3.)
            } else {
                let (model, base, periodic) = model.stationary_with_scent(branch)?;
                wounds = periodic;
                rend = rend::measure(self, &model, &base, race, &stats, dps)?;
                gushing = rend::gushing(&model, &base)?;
                if let Some(proc) = dominance {
                    let stacks = model
                        .execute
                        .map(|_| self.stack_terms(&stats, dps, critical))
                        .transpose()?;
                    let (extra, executioner) = model.slayer(&base, proc, stacks)?;
                    (
                        base.rates,
                        extra.events_per_second,
                        extra.reward_per_second,
                        extra.residual,
                        executioner,
                        0.,
                    )
                } else {
                    (base.rates, 0., 0., 0., None, 0.)
                }
            };
        let execute_dps =
            r.per_second[Reward::ExecuteDps as usize] + executioner.map_or(0., |e| e.bonus_dps);
        let weapon_dps = r.per_second[Reward::WeaponDps as usize];
        let bloodthirst_dps = r.per_second[Reward::BloodthirstDps as usize];
        let raging_blow_dps = r.per_second[Reward::RagingBlowDps as usize];
        let rampage_dps = r.per_second[Reward::RampageDps as usize];
        let whirlwind_dps = r.per_second[Reward::WhirlwindDps as usize];
        let bloodthirst_per_second = r.per_second[Reward::BloodthirstPerSecond as usize];
        let raging_blow_per_second = r.per_second[Reward::RagingBlowPerSecond as usize];
        let rampage_per_second = r.per_second[Reward::RampagePerSecond as usize];
        let whirlwind_per_second = r.per_second[Reward::WhirlwindPerSecond as usize];
        let enrage_uptime = r.per_second[Reward::EnrageUptime as usize];
        let idle_fraction = r.per_second[Reward::IdleFraction as usize];
        let generated = r.per_second[Reward::Generated as usize];
        let spent = r.per_second[Reward::Spent as usize];
        let refunded = r.per_second[Reward::Refunded as usize];
        let wasted = r.per_second[Reward::Wasted as usize];
        let clap_dps = r.per_second[Reward::ClapDps as usize];
        let clap_per_second = r.per_second[Reward::ClapPerSecond as usize];
        let lightning_dps = r.per_second[Reward::LightningDps as usize];
        let lightning_per_second = r.per_second[Reward::LightningPerSecond as usize];
        if (generated + refunded - spent - wasted).abs() > 1e-7 {
            return Err(Failure::Chain(markov::Error::NonUniqueOrIllConditioned));
        }
        let bloodbath_dps = r.per_second[Reward::BloodbathDps as usize];
        let crushing_blow_dps = r.per_second[Reward::CrushingBlowDps as usize];
        let blast_dps = r.per_second[Reward::BlastDps as usize];
        let blast_per_second = r.per_second[Reward::BlastPerSecond as usize];
        let blast_granted_per_second = r.per_second[Reward::BlastGranted as usize];
        let blast_expired_per_second = r.per_second[Reward::BlastExpired as usize];
        let blast_wasted_per_second = r.per_second[Reward::BlastWasted as usize];
        let expected = blast_chance
            * (bloodthirst_per_second + r.per_second[Reward::BloodbathPerSecond as usize])
            + f64::from(self.entry(118833).is_some()) * usage.reck
            + usage.storm_charges;
        if (expected - blast_granted_per_second).abs() > 1e-8
            || (blast_granted_per_second
                - blast_per_second
                - blast_wasted_per_second
                - blast_expired_per_second)
                .abs()
                > 1e-8
        {
            return Err(Failure::Chain(markov::Error::InvalidLaw));
        }
        let odyn_per_second = r.per_second[Reward::OdynCasts as usize];
        let odyn_ticks_per_second = r.per_second[Reward::OdynTicks as usize];
        if (odyn_ticks_per_second - 4. * odyn_per_second).abs() > 1e-8 {
            return Err(markov::Error::InvalidLaw.into());
        }
        let mut rates = RotationRates {
            odyn_dps: r.per_second[Reward::OdynDps as usize],
            odyn_dot_dps: r.per_second[Reward::OdynDot as usize],
            odyn_per_second,
            odyn_ticks_per_second,
            odyn_rage_per_second: r.per_second[Reward::OdynRage as usize],
            berserker: usage.berserker,
            anger_reduction_per_second: usage.anger.reduction,
            anger_excess_per_second: usage.anger.excess,
            power: PowerRates::from_rewards(&r.per_second, power)?,
            blast_dps,
            blast_per_second,
            blast_granted_per_second,
            blast_wasted_per_second,
            blast_expired_per_second,
            blast_uptime: r.per_second[Reward::BlastUptime as usize],
            blast_lightning_per_second: r.per_second[Reward::BlastLightningPerSecond as usize],
            bloodbath_dps,
            crushing_blow_dps,
            bloodbath_per_second: r.per_second[Reward::BloodbathPerSecond as usize],
            crushing_blow_per_second: r.per_second[Reward::CrushingBlowPerSecond as usize],
            gushing_dps: gushing.damage,
            gushing_per_second: gushing.applications,
            gushing_effective_ticks_per_second: gushing.effective,
            gushing_uptime: gushing.uptime,
            rend_dps: rend.damage,
            rend_uptime: rend.uptime,
            rend_applications_per_second: rend.applications,
            rend_effective_ticks_per_second: rend.effective,
            wounds_dps: wounds.damage,
            wounds_ticks_per_second: wounds.ticks,
            wounds_effective_ticks_per_second: wounds.effective,
            wounds_uptime: wounds.uptime,
            bloodbath_dot_dps: usage.bleed,
            bloodbath_ticks_per_second: usage.ticks,
            recklessness_per_second: usage.reck,
            avatar_per_second: usage.avatar,
            avatar_procs_per_second: r.per_second[Reward::StormProcs as usize],
            avatar_extensions_per_second: r.per_second[Reward::AvatarExtensions as usize],
            recklessness_uptime: usage.reck_up,
            avatar_uptime: usage.avatar_up,
            overlap: usage.overlap,
            activation_rage_per_second: r.per_second[Reward::ActivationRage as usize],
            activation_waste_per_second: r.per_second[Reward::ActivationWaste as usize],
            sudden_death_per_second: r.per_second[Reward::SuddenDeath as usize] + forced,
            sudden_death_rppm_per_second: r.per_second[Reward::SuddenDeath as usize],
            imminent_demise_per_second: forced,
            sudden_death_consumed_per_second: r.per_second[Reward::SuddenDeathConsumed as usize],
            sudden_death_attempts_per_second: r.per_second[Reward::SuddenDeathAttempts as usize],
            sudden_death_uptime: r.per_second[Reward::SuddenDeathUptime as usize],
            executioner,
            clap_dps,
            clap_per_second,
            thunder_wait_rounding: r.per_second[Reward::ThunderWaitRounding as usize],
            lightning_dps,
            lightning_per_second,
            slayer_dps,
            slayer_per_second,
            execute_dps,
            execute_per_second: r.per_second[Reward::ExecutePerSecond as usize],
            execute_spend: r.per_second[Reward::ExecuteSpend as usize],
            dps: 0.,
            states: r.states,
            transitions: r.transitions,
            residual: r
                .residual
                .max(residual)
                .max(wounds.residual)
                .max(gushing.residual)
                .max(rend.residual),
            weapon_dps,
            bloodthirst_dps,
            raging_blow_dps,
            rampage_dps,
            whirlwind_dps,
            bloodthirst_per_second,
            raging_blow_per_second,
            rampage_per_second,
            whirlwind_per_second,
            enrage_uptime,
            idle_fraction,
            generated,
            spent,
            refunded,
            wasted,
        };
        rates.dps = rates.total_damage()?;
        Ok((rates, variants::Bolts::from_rewards(&r.per_second)))
    }
}

impl RotationRates {
    fn total_damage(&self) -> Result<f64, Error> {
        let dps = self.execute_dps
            + self.slayer_dps
            + self.clap_dps
            + self.blast_dps
            + self.lightning_dps
            + self.weapon_dps
            + self.bloodthirst_dps
            + self.raging_blow_dps
            + self.rampage_dps
            + self.whirlwind_dps
            + self.odyn_dps
            + self.odyn_dot_dps
            + self.bloodbath_dps
            + self.crushing_blow_dps
            + self.bloodbath_dot_dps
            + self.wounds_dps
            + self.rend_dps
            + self.gushing_dps;
        if dps.is_finite() {
            Ok(dps)
        } else {
            Err(Error::Overflow)
        }
    }
}

#[test]
fn opportunist_tracks_only_self_resets_and_never_chains() {
    let b = Fury::new(&[
        (112261, 1),
        (112265, 1),
        (112277, 1),
        (112259, 1),
        (112276, 1),
        (112281, 1),
        (119139, 1),
        (117411, 1),
        (123770, 1),
    ])
    .unwrap();
    assert!(b
        .unsupported_rotation_talents(Branch::Slayer)
        .any(|id| id == 123770));
    let weapon = Weapon {
        min: 300.,
        max: 420.,
        speed: 3.6,
        dps: 100.,
    };
    let prepare = b
        .model_factory(
            Branch::Slayer,
            "dwarf",
            &[],
            false,
            [&weapon; 2],
            Armor::RAID_90.into(),
            Resolution {
                rage: Grid::Exact,
                weapon_bins: 24,
            },
            None,
        )
        .unwrap();
    for (reck, action) in [(false, Action::RagingBlow), (true, Action::CrushingBlow)] {
        let model = prepare(reck, false, 0).unwrap();
        let t = &model.strikes;
        let unbuffed = State::default();
        let buffed = State {
            opportunist: 1,
            ..unbuffed
        };
        assert_eq!(model.choose(unbuffed).unwrap(), Some(action));
        let damage = |s| model.effects(s, Some(action), None).unwrap()[0].damage;
        assert!((damage(buffed) / damage(unbuffed) - t.opportunist_factor).abs() < 1e-12);
        let rows = model.row(unbuffed, None).unwrap();
        let mut reset = 0.;
        let elapsed = (3 * t.gcd_us) as u32;
        for edge in rows {
            if edge.next.debt == 0 {
                reset += edge.probability;
                assert_eq!(edge.next.opportunist, 24_000_000 - elapsed);
            } else {
                assert_eq!(edge.next.opportunist, 0);
            }
        }
        assert!(reset > 0. && (reset - t.refund[0]).abs() < 1e-12);
        assert!(model
            .row(buffed, None)
            .unwrap()
            .iter()
            .all(|edge| edge.next.opportunist == 0));
        for time in [0, elapsed, elapsed + 1] {
            let s = State {
                rage: Rage::from_points(100.).unwrap(),
                debt: t.ready_debt,
                opportunist: time,
                ..unbuffed
            };
            assert_eq!(model.choose(s).unwrap(), Some(Action::Rampage));
            let rows = model.row(s, None).unwrap();
            assert!(rows.iter().any(|e| e.next.hack > 0 && e.next.debt == 0));
            assert!(rows
                .iter()
                .all(|e| e.next.opportunist == time.saturating_sub(elapsed)));
        }
    }
}

#[test]
fn rage_projection_preserves_the_mean_for_every_input() {
    for tick in 0..=2600 {
        let points = tick as f64 / 20.;
        for grid in [Grid::Exact, Grid::One, Grid::Two, Grid::Five] {
            let terms = grid
                .uniform(
                    Rage::from_points(points).unwrap(),
                    Rage::from_points(130.).unwrap(),
                )
                .unwrap();
            let mean = terms.iter().map(|(r, p)| r.points() * p).sum::<f64>();
            assert!((mean - points).abs() < 1e-12);
            assert!(terms.iter().all(|(r, p)| r.points() <= 130. && *p >= 0.));
        }
    }
}
