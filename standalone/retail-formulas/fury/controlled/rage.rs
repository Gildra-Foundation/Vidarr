//! Single-target tests/rage.simc policy. Integrate Enrage analytically
//! conditional on a sampled history of swings and action delays.
use super::{CombatStats, Plan, Rotation, StrikeFamily};
use crate::{spell, Cost, Op, Stats, Value};
use retail_combat::{trials::Stream, Actor, Error, Event, Kind, Ms, Output, Sink, Unit, Window};
use std::sync::{LazyLock, OnceLock};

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

impl Part {
    fn prepare(trigger: &crate::Effect, off: bool, stats: CombatStats, direct: f64) -> Self {
        Self {
            delay: trigger.delay_ms.into(),
            ..Self::direct(trigger.trigger, off, stats, direct)
        }
    }

    fn direct(id: u32, off: bool, stats: CombatStats, direct: f64) -> Self {
        let attack = spell(id).unwrap();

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
            delay: 0,
            base: amount * aura * direct * if off { 0.5 } else { 1. },
        }
    }
}

mod blade;
mod cleave;
mod whirlwind;
pub use whirlwind::WhirlwindCast;
mod speed;
pub use blade::BladeCast;
mod berserk;
mod bleeds;
pub mod execute;
mod odyn;
mod plate;
pub use plate::{EquipmentEffects, PlateSlots};
mod contact;
mod opening;
mod opportunity;
mod slayer;
mod storm;
pub(crate) mod thane;

#[derive(Clone, Copy)]
enum Action {
    Omitted,
    Blade,
    Bolt,
    Odyn,
    Execute,
    Recklessness,
    Rampage,
    Whirlwind,
    Strike(StrikeFamily, bool),
}

type Priority = crate::apl::Policy<Action>;

fn priority() -> Result<&'static Priority, crate::Error> {
    static DEFAULT: LazyLock<Result<Priority, crate::Error>> = LazyLock::new(compile_priority);
    DEFAULT.as_ref().map_err(|_| crate::Error::Entry)
}

fn compile_priority() -> Result<Priority, crate::Error> {
    // White swings are scheduled independently. Reject profile changes that
    // would invalidate the queue or add an unimplemented action.
    let mut lines = include_str!("../../tests/rage.simc")
        .lines()
        .filter(|s| s.starts_with("actions"));
    if lines.next() != Some("actions=auto_attack") {
        return Err(crate::Error::Entry);
    }
    let mut rows = vec![];
    for line in lines {
        let name = line.strip_prefix("actions+=/").ok_or(crate::Error::Entry)?;
        rows.push(("default", "+=", name, "-"));
    }
    crate::apl::Policy::from_rows(rows, "default", |_, _| None, |name, _| attack(name))
        .map_err(|_| crate::Error::Entry)
}

/// The embedded Slayer APL and operand bindings are constant. Only these
/// four action switches affect compilation. Per-fight state stays in Fighter.
fn slayer_priority(switches: [bool; 4]) -> Result<&'static Priority, crate::Error> {
    static POLICIES: [OnceLock<Option<Priority>>; 16] = [const { OnceLock::new() }; 16];
    let index = switches
        .iter()
        .fold(0, |key, &on| 2 * key + usize::from(on));
    POLICIES[index]
        .get_or_init(|| {
            let [storm, odyn, execute, whirlwind] = switches;
            crate::apl::Policy::prepare(
                72,
                "slayer",
                |_, key| SLAYER_INPUTS.iter().position(|&s| s == key),
                |name, opts| {
                    if !opts.is_empty() {
                        None
                    } else {
                        match name {
                            "bladestorm" if storm => Some(Action::Blade),
                            "storm_bolt" if storm => Some(Action::Bolt),
                            "odyns_fury" if odyn => Some(Action::Odyn),
                            "execute" if execute => Some(Action::Execute),
                            "whirlwind" if whirlwind => Some(Action::Whirlwind),
                            "bladestorm" | "execute" | "odyns_fury" | "whirlwind"
                            | "storm_bolt" => Some(Action::Omitted),
                            _ => attack(name),
                        }
                    }
                },
            )
            .ok()
        })
        .as_ref()
        .ok_or(crate::Error::Entry)
}

#[test]
fn slayer_policy_reuses_only_identical_action_switches() {
    let mut pointers = std::collections::HashSet::new();
    for mask in 0..16 {
        let switches = std::array::from_fn(|i| mask & (1 << i) != 0);
        let policy = slayer_priority(switches).unwrap();
        assert!(pointers.insert(std::ptr::from_ref(policy)));
        assert!(std::ptr::eq(policy, slayer_priority(switches).unwrap()));
        let action = policy
            .choose(&mut [0.; SLAYER_INPUTS.len()], |a| {
                matches!(a, Action::Execute)
            })
            .unwrap();
        assert_eq!(action.is_some(), switches[2]);
    }
}

fn attack(name: &str) -> Option<Action> {
    Some(match name {
        "recklessness" => Action::Recklessness,
        "rampage" => Action::Rampage,
        "bloodthirst" => Action::Strike(StrikeFamily::Bloodthirst, false),
        "bloodbath" => Action::Strike(StrikeFamily::Bloodthirst, true),
        "raging_blow" => Action::Strike(StrikeFamily::RagingBlow, false),
        "crushing_blow" => Action::Strike(StrikeFamily::RagingBlow, true),
        _ => return None,
    })
}

const SLAYER_INPUTS: [&str; 9] = [
    "buff.enrage.remains",
    "gcd",
    "buff.recklessness.up",
    "rage",
    "cooldown.bladestorm.ready",
    "buff.hack_and_slash.up",
    "target.time_to_die",
    "buff.sudden_death.up",
    "buff.bladestorm.up",
];

struct BlowPlan {
    opportunist: Option<opportunity::Plan>,
    critical_bonus: f64,
    reset: [[f64; 2]; 2],

    hack_chance: f64,
    hack_factor: f64,
    hack_duration: Ms,
    hack_icd: Ms,
}

impl BlowPlan {
    fn prepare(build: &super::Fury, common: &mut Plan) -> Result<Self, crate::Error> {
        common.rb_capacity += build.raw(112259, 1) as u16;
        let reset = [super::Strike::RagingBlow, super::Strike::CrushingBlow]
            .map(|s| [false, true].map(|up| build.reset_chance(s, up).unwrap()));
        let hack = spell(383877).unwrap();
        let buff = hack.effects[0].trigger;
        let factor = |id| {
            spell(id)
                .unwrap()
                .effects()
                .find_map(|e| e.amount_factor(spell(96103).unwrap(), false))
                .unwrap()
        };
        if build.entry(112255).is_some() {
            for row in &mut common.strikes.damage[2..] {
                row[1] *= factor(392936);
            }
        }
        let mut critical_bonus = 1.;
        if let Some(talent) = build.entry(112296) {
            // Both aliases and both hands must have the same modifiers.
            let (chance, multiplier) = crate::shared_modifier(&opportunity::BLOW_IDS, |target| {
                Some((
                    talent
                        .effects()
                        .find_map(|e| e.critical_chance_delta(target.id))?,
                    talent
                        .effects()
                        .find_map(|e| e.critical_bonus_factor(target.id))?,
                ))
            })?;
            common.rb_crit += chance;
            critical_bonus = multiplier;
        }
        let barbaric = 1. + build.raw(112209, 5) / 100.;
        for row in &mut common.strikes.damage[2..] {
            for damage in row {
                *damage *= barbaric;
            }
        }
        critical_bonus *= 1. + build.raw(112209, 6) / 100.;
        Ok(Self {
            critical_bonus,
            opportunist: build
                .entry(123770)
                .map(|_| opportunity::Plan::prepare())
                .transpose()?,
            reset,
            hack_chance: if build.entry(112276).is_some() {
                f64::from(hack.proc_percent.unwrap()) / 100.
            } else {
                0.
            },
            hack_factor: factor(buff),
            hack_duration: super::duration(buff),
            hack_icd: hack.timing.internal_ms.unwrap(),
        })
    }
}

/// Validated talent input for the stationary Slayer rotation. Gear,
/// encounter and race must still be checked separately by the caller.
pub struct SlayerTalents {
    build: super::Fury,
    area_probe: bool,
}

pub use crate::loadout::Coverage;
impl SlayerTalents {
    // The control always uses stance, both core generators, Rampage,
    // Recklessness, Reckless Abandon and the Slayer hero tree.
    const REQUIRED: [u32; 8] = [
        112182, 112261, 112265, 112277, 112281, 119139, 117411, 123389,
    ];

    pub fn coverage(build: &crate::loadout::Loadout) -> Coverage {
        let keys = build
            .active
            .iter()
            .map(|t| t.talent().entry)
            .collect::<Vec<_>>();
        let missing = Self::REQUIRED
            .into_iter()
            .filter(|k| !keys.contains(k))
            .collect();
        let unsupported = keys
            .into_iter()
            .filter(|&k| {
                // Defensive, healing and movement effects have no outgoing
                // damage on this stationary, incoming-damage-free encounter.
                let inactive = matches!(
                    k,
                    112183
                        | 112188
                        | 112190
                        | 112206
                        | 112208
                        | 112210
                        | 112217
                        | 112219
                        | 112238
                        | 112249
                        | 112253
                        | 134225
                        | 136627
                        | 136626
                        | 114644
                        | 112263
                        | 112264
                        | 117392
                        | 117410
                );
                !inactive
                    && !matches!(
                        k,
                        112224
                            | 134031
                            | 137472
                            | 112233
                            | 112235
                            | 134033
                            | 112209
                            | 112240
                            | 112248
                            | 118850
                    )
                    && !Self::REQUIRED.contains(&k)
                    && !super::CONTROL_RANKS.iter().any(|&(id, _)| id == k)
                    && !RagePlan::supports_node(k, true)
            })
            .collect();
        Coverage {
            unsupported,
            missing,
        }
    }

    /// Only the checked Fire / Lynxlike / Lingering / Masterful / Overload
    /// selection has a combat implementation. Never discard unknown runes.
    pub fn with_mid2_runes(text: &str) -> Result<Self, crate::Error> {
        let build = crate::loadout::from_profile(72, text)?;
        let mut runes: Vec<_> = build
            .allocated
            .into_iter()
            .filter(|(id, _)| crate::talent(*id).is_some_and(|t| t.tree == 6))
            .collect();
        runes.sort_unstable();
        if runes
            != [
                (136814, 1),
                (136817, 1),
                (136818, 1),
                (136822, 1),
                (136823, 1),
            ]
        {
            return Err(crate::Error::Entry);
        }
        let tree = text
            .lines()
            .filter(|s| !s.trim().starts_with("omnium_talents="))
            .collect::<Vec<_>>()
            .join("\n");
        Self::from_profile(&tree)
    }

    pub fn from_profile(text: &str) -> Result<Self, crate::Error> {
        let build = crate::loadout::from_profile(72, text)?;
        let coverage = Self::coverage(&build);
        if !coverage.unsupported.is_empty() || !coverage.missing.is_empty() {
            return Err(crate::Error::Entry);
        }
        Ok(Self {
            build: super::Fury(build.active),
            area_probe: false,
        })
    }

    /// Experimental comparison against native SimC. Multi-target item
    /// effects have not passed the gear ranking gates.
    pub fn area_probe(mut self) -> Self {
        self.area_probe = true;
        self
    }

    pub fn prepare(
        &self,
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
    ) -> Result<RagePlan, crate::Error> {
        self.prepare_with_armor(stats, ap, weapons, 0.)
    }

    /// Base armor before class multipliers. Both hand AP totals include
    /// the supplied strength but exclude armor conversion and class buffs.
    pub fn prepare_with_armor(
        &self,
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
        armor: f64,
    ) -> Result<RagePlan, crate::Error> {
        self.prepare_stats(stats, ap, weapons, armor, false)
    }

    fn prepare_stats(
        &self,
        mut stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
        armor: f64,
        full_plate: bool,
    ) -> Result<RagePlan, crate::Error> {
        if !armor.is_finite()
            || armor < 0.
            || !ap.is_finite()
            || ap < 0.
            || stats.main_ap < ap
            || stats.off_ap < ap
        {
            return Err(crate::Error::Stats);
        }
        let (_, extra) = self.build.armor_terms(armor);
        // Preserve fractional armor contributions until all strength
        // multipliers have been applied, including each Berserk stack.
        let strength = (ap + extra) * super::super::equipped::plate_factor(full_plate);
        let power = stats.power(&self.build);
        let hand = |base: f64| {
            let value = base + (strength.floor() - ap);
            if power == 1. {
                value
            } else {
                (value * power).round()
            }
        };
        stats.main_ap = hand(stats.main_ap);
        stats.off_ap = hand(stats.off_ap);
        let mut plan = RagePlan::with_opening(stats, strength, weapons, &self.build)?;
        if self.area_probe {
            let mut rules = cleave::Rules::prepare(&self.build, true)?;
            rules.cadence = (1. + stats.haste).recip();
            plan.cleave = Some(rules);
        }
        Ok(plan)
    }
}

pub struct RagePlan {
    vulnerability: crate::raid::Vulnerability,
    extra_swings: Option<crate::raid::ExtraSwings>,
    enchants: crate::enchants::Pair,
    mid2: Option<(bool, crate::mid2::Venomcursed)>,
    rune_factor: f64,
    rating_profiles: Vec<Option<Box<plate::RatingProfile>>>,
    hunt: Option<crate::enchants::Hunt>,
    hunt_deck: bool,
    rite: Option<plate::RiteProfile>,
    heart: Option<[Vec<f64>; 2]>,
    gaze: Option<Vec<Vec<berserk::Scale>>>,
    ulatek: Option<plate::UlatekProfile>,
    keeper: bool,
    ancestral: Option<plate::Ancestral>,
    zuljan: Option<crate::zuljan::Equipped>,
    glove: Option<plate::Glove>,
    lining: Option<plate::Lining>,
    potion: Option<plate::OpeningPotion>,
    charge: Option<opening::Charge>,
    slayer_control: bool,
    focus: bool,
    execute: Option<execute::Plan>,
    berserk: Option<berserk::Plan>,
    bleeds: bleeds::Plan,
    odyn: Option<odyn::Plan>,
    storm: Option<storm::Plan>,
    speed: Option<speed::Plan>,
    slayer: Option<slayer::Plan>,
    blows: BlowPlan,
    priority: &'static Priority,
    cleave: Option<cleave::Rules>,
    common: Plan,
    hands: [Hand; 2],
    parts: [Part; 4],
    whirlwind: whirlwind::Plan,
    ww_critical: f64,
    dual: f64,
    mastery: f64,
    cost: f64,
    pub capacity: f64,
    refund_chance: f64,
    refund_pct: f64,
    reck_ms_per_rage: f64,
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
        Self::with_talents(stats, ap, weapons, &[])
    }

    /// The fixed control build plus an explicitly supported set of extra ranks.
    pub fn with_talents(
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
        entries: &[(u32, u8)],
    ) -> Result<Self, crate::Error> {
        let build = Self::control_build(entries, false)?;
        Self::from_build(stats, ap, weapons, &build)
    }

    fn control_build(entries: &[(u32, u8)], slayer: bool) -> Result<super::Fury, crate::Error> {
        if entries
            .iter()
            .any(|&(id, _)| !Self::supports_node(id, slayer))
        {
            return Err(crate::Error::Entry);
        }
        let mut ranks = entries.to_vec();
        ranks.extend(super::CONTROL_RANKS);
        crate::select_build(72, &ranks).map(super::Fury)
    }

    fn supports_node(id: u32, slayer: bool) -> bool {
        match id {
            112259 | 112255 | 112276 | 112245 | 112216 | 112268 => true,
            112279 | 112300 | 112301 | 136735 | 112284 | 112198 | 117417 | 117383 | 117411
            | 117381 | 117407 | 117385 | 117406 | 117398 | 123770 | 136074 | 136076 | 112275
            | 112267 | 112272 | 136449 | 112270 | 112271 | 136451 | 112296 | 136453 | 137004
            | 137003 | 137002 | 136075 | 112185 | 134032 | 112298 => slayer,
            _ => false,
        }
    }

    fn from_build(
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
        build: &super::Fury,
    ) -> Result<Self, crate::Error> {
        if !ap.is_finite()
            || ap < 0.
            || weapons.iter().any(|w| {
                w.speed_ms < 1000 || w.speed_ms > 6000 || !w.average.is_finite() || w.average < 0.
            })
        {
            return Err(crate::Error::Stats);
        }
        let mut common = Plan::abandon_for(stats, build)?;
        let blows = BlowPlan::prepare(build, &mut common)?;
        common.fresh_meat = build.entry(112268).is_some();
        common.proc_chance = build
            .trigger_chance(super::Strike::Bloodthirst, false)
            .unwrap();
        let raw = super::super::raw;
        let mastery = spell(76856).unwrap().effects[2].sp * stats.mastery_points / 100.;
        let auto = 1. + raw(137050, 5) / 100.;
        // The Fury-specific War Machine effect precedes rounding and
        // Recklessness. No targets die before the end of this encounter.
        let war_machine = 1. + build.raw(112185, 3) / 100.;
        let power = stats.power(build);
        let white_ap = (ap.floor() * power).round();
        let hands = std::array::from_fn(|i| {
            let hand = if i == 0 { 1. } else { 0.5 };
            let w = weapons[i];
            let seconds = w.speed_ms as f64 / 1000.;
            Hand {
                interval: (w.speed_ms as f64 / (1. + stats.haste)) as Ms,
                damage: (w.average * power + white_ap * seconds / 6.)
                    * auto
                    * common.direct_factor
                    * hand,
                gain: (seconds * 1.75 * (1. + raw(137050, 6) / 100.) * hand * war_machine * 10.)
                    .round()
                    / 10.,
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
        let impact = |trigger, off| Part::prepare(trigger, off, stats, common.direct_factor);
        let parts = std::array::from_fn(|i| impact(&ramp.effects[i + 1], i % 2 == 0));
        let whirlwind = whirlwind::Plan::prepare(build, stats, common.direct_factor);
        let gain = [23881, 85288].map(|id| {
            let e = &spell(id).unwrap().effects[1];
            assert_eq!(e.resource, "rage");
            e.value / e.divisor
        });
        Ok(Self {
            vulnerability: crate::raid::Vulnerability::NONE,
            extra_swings: None,
            enchants: Default::default(),
            rating_profiles: Default::default(),
            mid2: None,
            rune_factor: 1.,
            hunt: None,
            hunt_deck: false,
            rite: None,
            heart: None,
            gaze: None,
            glove: None,
            ulatek: None,
            keeper: false,
            ancestral: None,
            zuljan: None,
            lining: None,
            potion: None,
            priority: priority()?,
            cleave: None,
            charge: None,
            slayer_control: false,
            focus: build.entry(112272).is_some(),
            execute: None,
            berserk: berserk::Plan::prepare(build, stats, ap, weapons, &mut common)?,
            bleeds: bleeds::Plan::default(),
            odyn: None,
            storm: None,
            speed: None,
            slayer: None,
            blows,
            common,
            hands,
            parts,
            whirlwind,
            ww_critical: 1. + build.raw(112209, 6) / 100.,
            dual: 1. + build.raw(112240, 1) / 100.,
            mastery,
            cost,
            // DBC stores rage in tenths. Rampage uses Frothing Berserker
            // effect 2 and a direct roll at cast, before the first hit.
            capacity: 100. + build.raw(112245, 1) / 10.,
            refund_chance: if build.entry(112216).is_some() {
                f64::from(
                    spell(392792)
                        .and_then(|s| s.proc_percent)
                        .ok_or(crate::Error::Entry)?,
                ) / 100.
            } else {
                0.
            },
            refund_pct: build.raw(112216, 2),
            reck_ms_per_rage: if build.entry(134032).is_some() {
                1000. / build.raw(134032, 3)
            } else {
                0.
            },
            gain,
            initial: raw(396749, 1) / spell(1719).unwrap().effects[2].divisor,
            swing_bonus: 1. + raw(1719, 1) / 100.,
            ability_bonus: 1. + raw(1719, 6) / 100.,
        })
    }

    pub fn execute_control(
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
        entries: &[(u32, u8)],
    ) -> Result<Self, crate::Error> {
        let build = Self::control_build(entries, true)?;
        Self::with_execute(stats, ap, weapons, &build)
    }

    fn with_execute(
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
        build: &super::Fury,
    ) -> Result<Self, crate::Error> {
        let mut plan = Self::from_build(stats, ap, weapons, build)?;
        plan.execute = Some(execute::Plan::prepare(
            stats,
            plan.common.direct_factor,
            build,
        )?);
        // sc_warrior.cpp:7876 disables effect 1 for Fury. Both effects
        // list Execute. Applying both would double-count the modifier.
        if let Some(talent) = build.entry(117398) {
            let effect = talent
                .effects()
                .find(|e| e.effect.index == 2)
                .ok_or(crate::Error::Entry)?;
            let factor = |id| {
                effect
                    .amount_factor(spell(id).unwrap(), false)
                    .unwrap_or(1.)
            };
            for (id, row) in super::super::StrikePlan::IDS
                .into_iter()
                .zip(&mut plan.common.strikes.damage)
            {
                for value in row {
                    *value *= factor(id);
                }
            }
            for hand in &mut plan.execute.as_mut().unwrap().hands {
                hand.base *= factor(hand.id);
            }
        }
        if build.entry(136735).is_some() {
            plan.odyn = Some(odyn::Plan::prepare(stats, plan.common.direct_factor)?);
        }
        plan.bleeds = bleeds::Plan::prepare(build, stats)?;
        plan.slayer = slayer::Plan::prepare(build, stats, plan.common.direct_factor)?;
        plan.storm = storm::Plan::prepare(build, stats, plan.common.direct_factor)?;
        if [136076, 112275, 112267, 136449, 112224, 134031, 137472]
            .iter()
            .any(|&id| build.entry(id).is_some())
        {
            if build.entry(136076).is_some() && plan.storm.is_none() {
                return Err(crate::Error::Entry);
            }
            plan.speed = Some(speed::Plan::prepare(stats, weapons, build)?);
        }
        plan.slayer_control(true)
    }

    /// Native opening for the stationary Human Slayer weapon probe.
    pub fn default_control(
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
        entries: &[(u32, u8)],
    ) -> Result<Self, crate::Error> {
        let build = Self::control_build(entries, true)?;
        Self::with_opening(stats, ap, weapons, &build)
    }

    fn with_opening(
        stats: CombatStats,
        ap: f64,
        weapons: [Weapon; 2],
        build: &super::Fury,
    ) -> Result<Self, crate::Error> {
        let mut stats = stats;
        stats.crit += build.raw(112248, 1) / 100.;
        if build.entry(112224).is_some() {
            stats.haste = (1. + stats.haste) * (1. + build.raw(112224, 1) / 100.) - 1.;
        }
        let mut plan = Self::with_execute(stats, ap, weapons, build)?;
        if plan.slayer.is_none() {
            return Err(crate::Error::Hero);
        }
        let stance = opening::stance()?;
        for hand in &mut plan.hands {
            hand.damage *= stance;
        }
        plan.charge = Some(opening::Charge::prepare(
            stats,
            plan.common.direct_factor,
            build,
        )?);
        Ok(plan)
    }

    /// Reorder only the actions of tests/rage.simc by the Live Slayer list.
    /// This explicit experiment is not a full Slayer character.
    pub fn slayer_control(mut self, include_whirlwind: bool) -> Result<Self, crate::Error> {
        self.priority = slayer_priority([
            self.storm.is_some(),
            self.odyn.is_some(),
            self.execute.is_some(),
            include_whirlwind,
        ])?;
        self.slayer_control = true;
        Ok(self)
    }

    // Anger Management uses actual spending before Frothing refunds.
    fn spend_rage(&self, r: &mut Rotation<'_>, now: Ms, amount: f64) {
        if self.reck_ms_per_rage > 0. && r.reck_ready > now && amount > 0. {
            let reduction = (amount * self.reck_ms_per_rage) as Ms;
            r.reck_ready = r.reck_ready.saturating_sub(reduction).max(now);
        }
    }

    /// Diagnostic counterpart of SimC skip_actions=ancestral_call.
    pub fn without_ancestral_call(mut self) -> Self {
        self.ancestral = None;
        self
    }

    pub fn start(&self, seed: u64, trial: u64) -> Fighter<'_> {
        let mut rng = Stream::new(seed, trial);
        let swings = [0, rng.delay(50, 25, 10, self.hands[1].interval / 2)];
        let speed = speed::State::new(self.speed.as_ref());
        Fighter {
            deadlines: Deadlines {
                speed: speed.next(),
                bleed: Ms::MAX,
                storm: Ms::MAX,
                poison: Ms::MAX,
            },
            plan: self,
            rotation: self.common.start(),
            heart: self
                .heart
                .as_ref()
                .map(|_| crate::trinkets::Heart::new(seed, trial)),
            gaze: self
                .gaze
                .as_ref()
                .map(|_| crate::trinkets::Gaze::new(seed, trial)),
            mid2: self
                .mid2
                .map(|(r, s)| crate::mid2::Armor::with_sources(seed, trial, r, s)),
            ritual: self
                .rite
                .as_ref()
                .filter(|r| r.ritual)
                .map(|_| crate::enchants::Ritual::new(seed, trial)),
            rite: self
                .rite
                .as_ref()
                .filter(|r| r.amount > 0.)
                .map(|_| crate::enchants::Rite::new(seed, trial)),
            hunt_proc: self.hunt.map(|h| h.start(seed, trial)),
            mastery_proc: self
                .enchants
                .mastery
                .map(|r| crate::enchants::Proc::new(seed, trial, r)),
            haste_proc: self
                .enchants
                .haste
                .map(|r| crate::enchants::Proc::new(seed, trial, r)),
            insight: self
                .lining
                .as_ref()
                .map(|_| plate::Insight::new(seed, trial)),
            ulatek: self
                .ulatek
                .as_ref()
                .map(|_| crate::trinkets::Ulatek::new(seed, trial)),
            keeper: self
                .keeper
                .then(|| crate::trinkets::keeper::Keeper::new(seed, trial)),
            keeper_ms: 0,
            ancestral_stat: self
                .ancestral
                .as_ref()
                .map(|a| a.choices[usize::from(Stream::new(seed ^ 274738, trial).roll(0.5))]),
            zuljan: self.zuljan.map(|z| z.start(seed, trial)),
            glove_timer: Default::default(),
            glove_rng: Stream::new(seed ^ 0x564f4944434c4157, trial),
            contact: self
                .charge
                .as_ref()
                .filter(|c| c.approach.is_some())
                .map(contact::Contact::new),
            swings,
            rng,
            rage: 0.,
            gained: 0.,
            overflow: 0.,
            refunded: 0.,
            rampages: 0,
            pending: Default::default(),
            cleave: Default::default(),
            spins: 0,
            queued: None,
            execute: execute::State::default(),
            berserk: self.berserk.as_ref().map(berserk::Plan::start),
            berserk_ms: 0,
            bleeds: self.bleeds.start(),
            odyn: self.odyn.as_ref().map(odyn::Plan::start),
            storm: storm::State::default(),
            speed,
            euphoria_ms: 0,
            frenzy_ms: 0,
            surge_ms: 0,
            wild_ms: 0,
            white_swings: 0,
            hand_swings: [0; 2],
            skyfury: crate::raid::SwingState::new(seed, trial),
            slayer: slayer::State::default(),
            blows: [0; 2],
            unhinged: [0; 2],
            hack_until: 0,
            hack_ready: 0,
            hack_ms: 0,
            opportunity: Default::default(),
        }
    }
}

// The end of a pass already determines each next event. Keep those
// deadlines until the next pass so unrelated events need no timer scans.
#[derive(Debug, PartialEq, Eq)]
struct Deadlines {
    speed: Ms,
    bleed: Ms,
    storm: Ms,
    poison: Ms,
}

pub struct Fighter<'a> {
    deadlines: Deadlines,
    plan: &'a RagePlan,
    pub rotation: Rotation<'a>,
    cleave: cleave::State,
    rng: Stream,
    insight: Option<plate::Insight>,
    pub heart: Option<crate::trinkets::Heart>,
    pub gaze: Option<crate::trinkets::Gaze>,
    pub mid2: Option<crate::mid2::Armor>,
    pub ritual: Option<crate::enchants::Ritual>,
    pub rite: Option<crate::enchants::Rite>,
    pub hunt_proc: Option<(bool, crate::enchants::Proc)>,
    pub mastery_proc: Option<crate::enchants::Proc>,
    pub haste_proc: Option<crate::enchants::Proc>,
    pub ulatek: Option<crate::trinkets::Ulatek>,
    pub zuljan: Option<crate::zuljan::State>,
    pub keeper: Option<crate::trinkets::keeper::Keeper>,
    pub keeper_ms: Ms,
    pub ancestral_stat: Option<usize>,
    glove_timer: retail_combat::rppm::RealPpm,
    glove_rng: Stream,
    contact: Option<contact::Contact>,
    swings: [Ms; 2],
    // A 750ms GCD can overlap the last two Rampage hits at 900ms.
    // At most six new impacts and two from the preceding cast.
    pending: retail_combat::pending::Pending<usize, 8>,
    pub spins: usize,
    queued: Option<Action>,
    pub execute: execute::State,
    berserk: Option<berserk::State>,
    pub berserk_ms: Ms,
    bleeds: bleeds::State,
    odyn: Option<odyn::State>,
    storm: storm::State,
    speed: speed::State,
    pub frenzy_ms: Ms,
    pub surge_ms: Ms,
    pub euphoria_ms: Ms,
    slayer: slayer::State,
    pub rage: f64,
    pub gained: f64,
    pub wild_ms: Ms,
    pub white_swings: u32,
    pub hand_swings: [u32; 2],
    pub skyfury: crate::raid::SwingState,
    pub overflow: f64,
    pub refunded: f64,
    pub rampages: usize,
    pub blows: [usize; 2],
    pub unhinged: [usize; 2],
    hack_until: Ms,
    hack_ready: Ms,
    pub hack_ms: Ms,
    opportunity: opportunity::State,
}

// A decision based on remaining time needs a single consistent expiry.
// Draw from the conditional distribution only when Rampage is affordable.
fn observe_expiry(r: &mut Rotation<'_>, rng: &mut Stream) -> Ms {
    let mut remaining = 1.;
    let mut chosen = r.states.last().unwrap().0;
    for &(expiry, mass) in &r.states {
        if mass <= 0. {
            continue;
        }
        if mass >= remaining || rng.roll((mass / remaining).min(1.)) {
            chosen = expiry;
            break;
        }
        remaining -= mass;
    }
    r.states.clear();
    r.states.push((chosen, 1.));
    chosen
}

impl Fighter<'_> {
    pub fn bolt_in_flight(&self) -> bool {
        self.storm.bolt_in_flight()
    }

    pub fn insight(&self) -> Option<(u32, u32, Ms)> {
        self.insight
            .as_ref()
            .map(|s| (s.starts, s.refreshes, s.uptime))
    }
    pub fn opportunist_ms(&self) -> Ms {
        self.opportunity.uptime
    }
    pub fn imminent_ms(&self) -> Ms {
        self.slayer.imminent_ms
    }

    fn next_deadlines(&self) -> Deadlines {
        Deadlines {
            speed: self.speed.next(),
            bleed: self.bleeds.next(),
            storm: self.storm.next(Ms::MAX),
            poison: self.zuljan.as_ref().map_or(Ms::MAX, |z| z.next()),
        }
    }

    fn storm_hits(
        &mut self,
        now: Ms,
        empowered: bool,
        factor: f64,
        enemies: &[Unit],
        emit: &mut impl FnMut(Unit, u32, f64) -> Result<(), Error>,
    ) -> Result<(), Error> {
        let p = self.plan;
        let Some(plan) = &p.storm else {
            return Ok(());
        };
        let gain =
            self.storm
                .resolve_group(plan, now, factor, enemies, &mut |unit, id, mut amount| {
                    // Bolt snapshots on launch. Each main hand adds a stack after
                    // impact, so the off hand sees the updated per-target debuff.
                    if let Some(hero) = p.slayer.as_ref().filter(|_| id != 107570) {
                        if unit == enemies[0] {
                            amount *= self.slayer.target(hero, now);
                            if id == 50622 {
                                self.slayer.after_hit(hero, now);
                            }
                        } else {
                            let state = self.cleave.debuff(unit);
                            amount *= state.target(hero, now);
                            if id == 50622 {
                                state.after_hit(hero, now);
                            }
                        }
                    }
                    emit(unit, id, amount)
                })?;
        if gain > 0. {
            self.gain(gain * if empowered { p.swing_bonus } else { 1. });
            if !self.storm.active() {
                self.slayer.end_storm();
                if let Some(duration) = p.speed.as_ref().and_then(|s| s.duration) {
                    self.speed.euphoria_end = now + duration;
                    self.update_speed(now)?;
                }
            }
        }
        Ok(())
    }

    pub fn executioner_ms(&self) -> Ms {
        self.slayer.uptime()
    }
    fn gain(&mut self, amount: f64) {
        let actual = amount.min(self.plan.capacity - self.rage);
        self.overflow += amount - actual;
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
        self.step_hero::<false, S>(now, w, out, None)
    }
}

impl Fighter<'_> {
    // Specialize at compile time. The common event scheduler, resources and
    // cooldown queue are shared, with no Thane state in the Slayer path.
    fn step_hero<const THANE: bool, S: Sink>(
        &mut self,
        now: Ms,
        w: &Window<'_>,
        out: &mut Output<'_, S>,
        mut hero: Option<&mut thane::State<'_>>,
    ) -> Result<Option<Ms>, Error> {
        debug_assert_eq!(self.deadlines, self.next_deadlines());
        let p = self.plan;
        let enemies = &w.phase.enemies;
        let multi = enemies.len() > 1;
        let target = if p.cleave.is_some() {
            if w.encounter_end > 3_600_000 || !w.phase.in_melee {
                return Err(Error::Unsupported);
            }
            let id = *enemies.first().ok_or(Error::Unsupported)?;
            if self.rotation.target.replace(id).is_some_and(|t| t != id) {
                return Err(Error::Unsupported);
            }
            id
        } else {
            self.rotation.single_enemy(w)?
        };
        let in_reach = if w.phase.in_melee {
            true
        } else {
            if !w.phase.moving {
                return Err(Error::Unsupported);
            }
            let contact = self.contact.as_mut().ok_or(Error::Unsupported)?;
            if now == w.start {
                contact.begin(now, w.end, p.charge.as_ref().unwrap().approach.unwrap())?;
            }
            contact.advance(now, self.rotation.enraged(now))
        };
        // Only a hand due during lost contact is cancelled. Restart on
        // the next available auto_attack APL pass, not the phase boundary.
        if !in_reach {
            for swing in &mut self.swings {
                if *swing == now {
                    *swing = Ms::MAX;
                }
            }
        } else if now >= self.rotation.gcd && self.queued.is_none() {
            if self.swings[0] == Ms::MAX {
                self.swings[0] = now;
            }
            if self.swings[1] == Ms::MAX {
                self.swings[1] = now + self.rng.delay(50, 25, 10, p.hands[1].interval / 2);
            }
        }
        let mut mask = usize::from(self.mastery_proc.as_ref().is_some_and(|s| now < s.end));
        let tick = self
            .mid2
            .as_mut()
            .and_then(|a| a.rune.as_mut())
            .is_some_and(|r| r.advance(now));
        let mut vers = 1.;
        // The opening swing and Charge precede Ancestral Call at t=0.
        // Subsequent events use the selected rating until its expiry.
        let mut haste_offset = 0;
        if THANE {
            if let Some(multiplier) = hero.as_deref().unwrap().darkness_at(now) {
                mask = 1;
                haste_offset = 1;
                vers = multiplier;
            }
        }
        if let (Some(call), Some(stat)) = (&p.ancestral, self.ancestral_stat) {
            if w.encounter_end > crate::maghar::COOLDOWN_MS || !w.phase.in_melee {
                return Err(Error::Unsupported);
            }
            self.rotation.temporary_crit = 0.;
            if now > 0 && now < crate::maghar::DURATION_MS {
                match stat {
                    0 if p.hunt_deck => mask |= 4,
                    0 => self.rotation.temporary_crit = call.crit,
                    1 => {
                        haste_offset = if p.keeper {
                            crate::trinkets::keeper::CAP + 1
                        } else {
                            1
                        }
                    }
                    2 => mask |= 2,
                    3 => vers = call.versatility,
                    _ => return Err(Error::Unsupported),
                }
            }
        }
        if let Some(rule) = &p.rite {
            let flags = |i: usize| {
                4 * self.mid2.as_ref().map_or(0, |a| a.coord(now, i))
                    + usize::from(self.rite.as_ref().is_some_and(|r| now < r.ends[i]))
                    + 2 * usize::from(self.ritual.as_ref().is_some_and(|r| now < r.ends[i]))
            };
            mask |= flags(2);
            self.rotation.temporary_crit = rule.crit[flags(0)];
            vers = rule.vers[flags(3)];
        }
        if let Some((mastery, hunt)) = &self.hunt_proc {
            if now < hunt.end {
                let boost = if *mastery { 2 } else { 4 };
                mask |= if p.hunt_deck { boost << 2 } else { boost };
            }
        }
        let boosted = mask
            .checked_sub(1)
            .and_then(|i| p.rating_profiles[i].as_deref());
        let common = boosted.map_or(&p.common, |b| &b.common);
        self.rotation.plan = common;
        if let Some(heart) = &self.heart {
            self.rotation.temporary_crit =
                p.heart.as_ref().unwrap()[usize::from(mask & 4 != 0)][heart.stacks(now)];
        }
        let base_crit = common.crit + self.rotation.temporary_crit;
        let mut landed = false;
        let mastery = boosted.map_or(p.mastery, |b| b.mastery);
        let wounds = boosted.map_or(&p.bleeds, |b| &b.bleeds);
        let odyn = boosted.map_or(&p.odyn, |b| &b.odyn);
        let before = (
            self.speed.wild_end,
            self.speed.surge_end,
            self.speed.euphoria_end,
            self.execute.procs,
            self.rotation.reck_until,
        );
        let stack_event = self.berserk.as_ref().is_some_and(|s| s.applying(now))
            || self
                .speed
                .frenzy
                .as_ref()
                .is_some_and(|s| s.next_application() == Some(now));
        let mut eligible = (THANE
            || self.ritual.is_some()
            || p.lining.is_some()
            || p.hunt.is_some()
            || p.gaze.is_some())
            && (self.deadlines.bleed == now
                || self.rotation.dot.as_ref().and_then(|d| d.next_tick()) == Some(now)
                || stack_event);
        let mut weapon_event = stack_event
            || self.pending.next_event() == Some(now)
            || (self.storm.active() && self.deadlines.storm == now);
        self.rotation.rb.advance(now)?;
        let focus = self.keeper.as_mut().map_or(0, |k| k.stacks(now));
        let gear = haste_offset + self.mid2.as_ref().map_or(focus, |a| a.coord(now, 1));
        if self.deadlines.speed == now || self.speed.gear != gear {
            self.speed.gear = gear;
            self.update_speed(now)?;
        }
        if p.focus && self.swings.contains(&now) && self.rotation.states.len() > 1 {
            observe_expiry(&mut self.rotation, &mut self.rng);
        }
        let active = self.rotation.enraged(now);
        // Native Slayer evaluates use_item on the APL pass under
        // Recklessness, including the off-GCD opening activation.
        if let Some(u) = &mut self.ulatek {
            if now >= self.rotation.gcd
                && self.queued.is_none()
                && !self.storm.active()
                && (now < self.rotation.reck_until || now >= self.rotation.reck_ready)
            {
                u.activate(now);
            }
        }
        let scale = match (&p.berserk, &mut self.berserk) {
            (Some(plan), Some(state)) => {
                let base = state.advance(plan, now)?;
                let lining = self.insight.as_ref().is_some_and(|s| now < s.end);
                let stacks = self.gaze.as_mut().map_or(0, |g| g.stacks(now));
                let heart = self.ulatek.as_ref().and_then(|u| u.active(now));
                if let Some(potion) = p.potion.as_ref().filter(|_| plate::OpeningPotion::up(now)) {
                    potion.scale(state.count(), heart, lining)
                } else if let Some(n) = heart {
                    p.ulatek.as_ref().unwrap().scales
                        [n + usize::from(lining) * (crate::ULATEK.cap + 1)][state.count()]
                } else if stacks > 0 {
                    p.gaze.as_ref().unwrap()[2 * (stacks - 1) + usize::from(lining)][state.count()]
                } else if lining {
                    p.lining.as_ref().unwrap().scales[state.count()]
                } else {
                    base
                }
            }
            _ => berserk::Scale::BASE,
        };
        if tick {
            // Fire and Lingering cannot crit.
            out.emit(Event {
                source: 0,
                target,
                kind: Kind::Damage,
                spell: 1287663,
                amount: crate::MID2.tick * p.rune_factor * vers * p.vulnerability.magic,
            })?;
        }
        let mut item_hit = false;
        let mut poison_hit = false;
        // Even without a tick, a phase change can remove poisoned targets.
        if let Some(z) = self
            .zuljan
            .as_mut()
            .filter(|_| now == w.start || self.deadlines.poison <= now)
        {
            let mul = vers
                * common
                    .critical
                    .expected((base_crit + self.rotation.jade_crit(now)).min(1.));
            item_hit = z.resolve_pack(now, mul, enemies, |target, spell, amount| {
                poison_hit |= matches!(spell, 1306635 | 1306639);
                out.emit(Event {
                    source: 0,
                    target,
                    kind: Kind::Damage,
                    spell,
                    amount: amount
                        * match spell {
                            1306604 | 1306624 => p.vulnerability.physical,
                            1306635 | 1306639 => p.vulnerability.magic,
                            _ => return Err(Error::Unsupported),
                        },
                })
            })?;
        }
        if let Some(amount) = self.ulatek.as_mut().and_then(|u| u.resolve(now)) {
            out.emit(Event {
                source: 0,
                target,
                kind: Kind::Damage,
                spell: 1305374,
                amount: amount * p.vulnerability.physical,
            })?;
            item_hit = true;
        }
        let cadence = p.speed.as_ref().map_or_else(
            || p.cleave.as_ref().map_or(1., |r| r.cadence),
            |s| s.clocks[self.speed.index].multiplier,
        );
        let buffs = if THANE {
            Some(hero.as_deref().unwrap().buffs(now))
        } else {
            None
        };
        let physical = vers * p.vulnerability.physical * buffs.map_or(1., |b| b.avatar);
        let (copies, fraction) = if let Some(rule) = &p.cleave {
            let rec = common.abandon.as_ref().unwrap();
            let extra = if now < self.rotation.reck_until {
                rec.bonus_crit + self.rotation.jade_crit(now)
            } else {
                0.
            };
            if now == w.start {
                self.cleave.enter_phase(enemies);
            }
            self.cleave.tick(
                now,
                rec.bleed.amount(active, (base_crit + extra).min(1.)),
                physical * scale.main * p.dual * self.bleeds.factor(wounds, now),
                wounds,
                p.slayer.as_ref(),
                active,
                (base_crit + extra).min(1.),
                cadence,
                out,
            )?;
            self.cleave.copies(rule, now, enemies)
        } else {
            (&[][..], 0.)
        };
        let mut emit_at = |target, spell, amount| {
            let amount = amount * buffs.map_or(1., |b| b.factor(spell));
            let event = Event {
                source: 0,
                target,
                kind: Kind::Damage,
                spell,
                amount: if spell == 253797 {
                    vers * p.vulnerability.magic * amount
                } else {
                    physical
                        * (amount * scale.strike(spell) * if spell == 100 { 1. } else { p.dual })
                },
            };
            out.emit(event)?;
            Ok(())
        };
        let mut emit = |id, amount| emit_at(target, id, amount);
        if THANE && now == 0 {
            hero.as_deref_mut()
                .unwrap()
                .record(now, "auto_attack", self.rage);
        }
        for (i, h) in p.hands.iter().enumerate() {
            if self.swings[i] == now {
                self.white_swings += 1;
                self.hand_swings[i] += 1;
                self.swings[i] += p.speed.as_ref().map_or(h.interval, |speed| {
                    speed.clocks[self.speed.index].swings[self.speed.attack_index()][i]
                });
                // A single white attack table has mutually exclusive crit and miss.
                let guaranteed = p.focus && active > 0.;
                if guaranteed || !self.rng.roll(0.19) {
                    landed = true;
                    // Repeats are immediate non-repeating attacks. They cannot
                    // miss and do not advance the underlying weapon clock.
                    let repeat = p
                        .extra_swings
                        .is_some_and(|rule| self.skyfury.trigger(rule, now, i));
                    for extra in 0..=u32::from(repeat) {
                        self.white_swings += extra;
                        self.hand_swings[i] += extra;
                        let crit = ((base_crit + self.rotation.jade_crit(now))
                            / if guaranteed || extra != 0 { 1. } else { 0.81 })
                        .min(1.);
                        let factor = if self.speed.surge_active {
                            p.speed.as_ref().unwrap().surge.as_ref().unwrap().damage
                        } else {
                            1.
                        };
                        emit(
                            0,
                            h.damage
                                * scale.swings[i]
                                * factor
                                * common.critical.expected(crit)
                                * (1. + active * mastery),
                        )?;
                        let bonus = if now < self.rotation.reck_until {
                            p.swing_bonus
                        } else {
                            1.
                        };
                        self.gain(h.gain * bonus);
                        if let Some(glove) = &p.glove {
                            let time_scale =
                                p.speed.as_ref().unwrap().clocks[self.speed.index].multiplier;
                            if self.glove_timer.attempt(
                                now,
                                glove.rate / time_scale,
                                0,
                                true,
                                |chance| self.glove_rng.roll(chance),
                            )? {
                                // Shadow damage uses global crit, not the white hit table.
                                emit(
                                    253797,
                                    glove.damage
                                        * common.critical.expected(
                                            (base_crit + self.rotation.jade_crit(now)).min(1.),
                                        ),
                                )?;
                            }
                        }
                        // Only the critical branch affects future attack times.
                        if let Some(wild) = p.speed.as_ref().and_then(|s| s.wild.as_ref()) {
                            if now >= self.speed.wild_ready && self.rng.roll(crit) {
                                self.speed.wild_end = now + wild.duration;
                                self.speed.wild_ready = now + wild.cooldown;
                                self.update_speed(now)?;
                            }
                        }
                    }
                }
            }
        }
        // The first main-hand swing precedes Charge. Recklessness and
        // the first GCD follow its impact without advancing fight time.
        let charging = if let Some(contact) = &mut self.contact {
            (now == 0
                || (!in_reach
                    && now >= self.rotation.gcd
                    && !self.storm.active()
                    && self.queued.is_none()))
                && contact.charge(now)?
        } else {
            now == 0
        };
        if charging {
            if let Some(charge) = &p.charge {
                if THANE {
                    hero.as_deref_mut()
                        .unwrap()
                        .record(now, "charge", self.rage);
                }
                emit(100, charge.damage)?;
                self.gain(
                    charge.rage
                        * if now < self.rotation.reck_until {
                            p.ability_bonus
                        } else {
                            1.
                        },
                );
                weapon_event |= now > 0;
            }
        }
        self.rotation.bleed_factor = self.bleeds.factor(wounds, now);
        if self.deadlines.bleed == now {
            let bonus = if now < self.rotation.reck_until {
                p.common.abandon.as_ref().unwrap().bonus_crit + self.rotation.jade_crit(now)
            } else {
                0.
            };
            let factor = p
                .slayer
                .as_ref()
                .map_or(1., |plan| self.slayer.target(plan, now));
            self.bleeds.tick(
                wounds,
                now,
                active,
                (base_crit + bonus).min(1.),
                cadence,
                &mut |id, amount| emit(id, amount * factor),
            )?;
        }
        // Odd Bladestorm ticks perform a background attack before the
        // main hand. Tick zero has no attack. Recompute Enrage for the
        // sweep and any simultaneous action after the background attack.
        let background = p
            .storm
            .as_ref()
            .and_then(|plan| self.storm.background(plan, now));
        let active = if let Some(multiplier) = background {
            let empowered = now < self.rotation.reck_until;
            let hero = p.slayer.as_ref().ok_or(Error::Unsupported)?;
            let target_factor = self.slayer.target(hero, now);
            let mut background = |id, amount| emit(id, amount * target_factor);
            if !empowered {
                if let Some((base, trigger)) = self.slayer.attempt(hero, now, &mut self.rng)? {
                    if trigger {
                        self.execute.trigger(p.execute.as_ref().unwrap(), now);
                    }
                    background(
                        445579,
                        base * common.critical.expected(base_crit) * (1. + active * mastery),
                    )?;
                }
            }
            self.blood_hit(now, empowered)?;
            self.rotation.impacts(
                now,
                Some(StrikeFamily::Bloodthirst),
                Some(multiplier),
                &mut background,
            )?;
            self.unhinged[usize::from(empowered)] += 1;

            self.gain(p.gain[0] * if empowered { p.ability_bonus } else { 1. });
            self.rotation.enraged(now)
        } else {
            active
        };
        let jade_crit = self.rotation.jade_crit(now);
        let damage_factor = |empowered: bool| {
            let bonus = if empowered {
                p.common.abandon.as_ref().unwrap().bonus_crit + jade_crit
            } else {
                0.
            };
            common.critical.expected((base_crit + bonus).min(1.)) * (1. + active * mastery)
        };
        // Finish a due pulse before deciding which actions are locked.
        let empowered = now < self.rotation.reck_until;
        if self.deadlines.storm <= now {
            self.storm_hits(
                now,
                empowered,
                damage_factor(empowered),
                enemies,
                &mut emit_at,
            )?;
        }
        // The current tick already scheduled its successor at the old rate.
        if background.is_some() {
            self.observe_enrage(now)?;
        }
        let fast = p.speed.as_ref().map(|plan| &plan.clocks[self.speed.index]);
        let gcd = fast.map_or(p.common.gcd, |buff| buff.gcd);
        let ready = now >= self.rotation.gcd;
        let mut strike = None;
        let mut rampage = false;
        let mut cost = p.cost;
        let mut initial_stacks = 0;
        let mut spin = false;
        let mut executing = false;
        let mut odyn_cast = false;
        let mut blade = false;
        let mut bolt = false;
        let mut before_cast = self.rage;
        if ready {
            loop {
                let r = &mut self.rotation;
                if let Some(action) = self.queued.take() {
                    match action {
                        Action::Strike(skill, _) => strike = Some(skill),
                        Action::Execute => executing = true,
                        Action::Odyn => odyn_cast = true,
                        Action::Blade => blade = true,
                        _ => unreachable!(),
                    }
                    break;
                }
                cost = p.cost
                    + if now < r.reck_until {
                        p.berserk.as_ref().map_or(0., |b| b.discount)
                    } else {
                        0.
                    };
                let locked = self.storm.active();
                let remains = if !multi && !locked && p.slayer_control && self.rage >= cost {
                    observe_expiry(r, &mut self.rng).saturating_sub(now)
                } else {
                    0
                };
                let mut slots = [
                    remains as f64 / 1000.,
                    gcd as f64 / 1000.,
                    f64::from(now < r.reck_until),
                    self.rage,
                    f64::from(self.storm.ready <= now),
                    f64::from(now < self.hack_until),
                    (w.encounter_end - now) as f64 / 1000.,
                    f64::from(self.execute.up(now)),
                    f64::from(locked),
                    f64::from(p.cleave.as_ref().is_some_and(|rule| rule.improved)),
                    f64::from(self.cleave.stacks(now)),
                ];
                if THANE {
                    hero.as_deref().unwrap().inputs(now, &mut slots);
                }
                let ready_at = |skill| match skill {
                    StrikeFamily::Bloodthirst => r.bt,
                    StrikeFamily::RagingBlow => r.rb_ready(),
                };
                if !locked && r.reck_ready > now && r.reck_ready <= now + 250 {
                    r.gcd = r.reck_ready;
                    break;
                }
                let policy = if multi {
                    &p.cleave.as_ref().unwrap().policy
                } else {
                    p.priority
                };
                let selected = policy
                    .choose(&mut slots, |action| match action {
                        Action::Bolt => p
                            .storm
                            .as_ref()
                            .is_some_and(|plan| self.storm.can_bolt(plan, now)),
                        _ if locked || !in_reach => false,
                        Action::Blade => self.storm.ready <= now + 250,
                        Action::Omitted => false,
                        Action::Execute => p.execute.as_ref().is_some_and(|e| {
                            self.execute
                                .eligible(e, now, w.linear_boss_percent(now), self.rage)
                        }),
                        Action::Odyn => self.odyn.as_ref().is_some_and(|o| o.ready <= now + 250),
                        Action::Whirlwind => true,
                        Action::Recklessness => now >= r.reck_ready,
                        Action::Rampage => self.rage >= cost,
                        Action::Strike(skill, buffed) => {
                            buffed == (now < r.reck_until) && now + 250 >= ready_at(skill)
                        }
                    })
                    .map_err(|_| Error::Unsupported)?;
                match selected {
                    Some(Action::Omitted) => return Err(Error::Unsupported),
                    Some(Action::Recklessness) => {
                        r.activate(now);
                        initial_stacks = p.berserk.as_ref().map_or(0, |b| b.initial);
                        self.gain(p.initial);
                        if THANE {
                            let hero = hero.as_deref_mut().unwrap();
                            hero.record(now, "recklessness", before_cast);
                            before_cast = self.rage;
                            if now == 0 {
                                hero.record(now, "potion", before_cast);
                            }
                        }
                        continue;
                    }
                    Some(Action::Bolt) => bolt = true,
                    Some(Action::Blade) => {
                        if self.storm.ready > now {
                            self.queued = selected;
                            r.gcd = self.storm.ready;
                        } else {
                            blade = true;
                        }
                    }
                    Some(Action::Odyn) => {
                        let time = self.odyn.as_ref().unwrap().ready;
                        if time > now {
                            self.queued = selected;
                            r.gcd = time;
                        } else {
                            odyn_cast = true;
                        }
                    }
                    Some(Action::Execute) => {
                        if self.execute.ready > now {
                            self.queued = Some(Action::Execute);
                            r.gcd = self.execute.ready;
                        } else {
                            executing = true;
                        }
                    }
                    Some(Action::Whirlwind) => {
                        self.spins += 1;
                        spin = true;
                        if let Some(rule) = &p.cleave {
                            self.cleave.refill(rule, now);
                        }
                        let bonus = if now < r.reck_until {
                            p.swing_bonus
                        } else {
                            1.
                        };
                        self.gain(p.whirlwind.rage(w.phase.enemies.len()) * bonus);
                        for (i, part) in p.whirlwind.parts.iter().enumerate() {
                            self.pending.schedule(now + part.delay, p.parts.len() + i)?;
                        }
                    }
                    Some(Action::Rampage) => {
                        self.rage -= cost;
                        p.spend_rage(r, now, cost);
                        self.rampages += 1;
                        rampage = true;
                        for (i, part) in p.parts.iter().enumerate() {
                            self.pending.schedule(now + part.delay, i)?;
                        }
                    }
                    Some(Action::Strike(skill, _)) => {
                        let t = ready_at(skill);
                        if t > now {
                            self.queued = selected;
                            r.gcd = t;
                        } else {
                            strike = Some(skill);
                        }
                    }
                    None => r.gcd = now + self.rng.delay(100, 10, 1, 300),
                }
                break;
            }
        }
        let empowered = now < self.rotation.reck_until;
        if let Some(state) = &mut self.berserk {
            let at = if initial_stacks > 0 {
                now
            } else {
                now + p.parts[0].delay + 1
            };
            state.trigger(at, initial_stacks + u16::from(rampage), &mut self.rng)?;
        }
        let special =
            strike.is_some() || rampage || spin || executing || odyn_cast || blade || bolt;
        let crit = (base_crit
            + if empowered {
                p.common.abandon.as_ref().unwrap().bonus_crit + jade_crit
            } else {
                0.
            })
        .min(1.);
        if blade {
            let plan = p.storm.as_ref().unwrap();
            self.storm.cast(plan, now, self.slayer.extra(now))?;
            self.storm_hits(
                now,
                empowered,
                damage_factor(empowered),
                enemies,
                &mut emit_at,
            )?;
        }
        let target_factor = p
            .slayer
            .as_ref()
            .map_or(1., |plan| self.slayer.target(plan, now));
        if bolt {
            self.storm.bolt(
                p.storm.as_ref().unwrap(),
                now,
                damage_factor(empowered) * target_factor * scale.main,
            );
        }
        if let (Some(plan), Some(state)) = (odyn, &mut self.odyn) {
            if rampage && state.ready > now {
                state.ready = state.ready.saturating_sub(plan.rampage_reduction).max(now);
            }
            if now == w.start {
                state.secondary.retain(|unit| enemies.contains(unit));
            }
            if state.ticks.consume(now)? {
                eligible = true;
                let tick =
                    self.rotation.bleed_factor * plan.bleed.amount(active, crit) * state.tick_scale;
                emit_at(target, plan.hits[0].id, tick * target_factor)?;
                for &unit in &state.secondary {
                    emit_at(
                        unit,
                        plan.hits[0].id,
                        tick * self.cleave.secondary(p.slayer.as_ref(), unit, now),
                    )?;
                }
                if state.ticks.next_tick().is_none() {
                    state.secondary.clear();
                }
            }
            if odyn_cast {
                state.ready = now + plan.cooldown;
                let direct = state.apply(plan, now, enemies)?;
                self.gain(plan.gain * if empowered { p.swing_bonus } else { 1. });
                // Enrage precedes the four synchronous weapon strikes.
                for part in &plan.hits {
                    let amount =
                        part.base * common.critical.expected(crit) * (1. + mastery) * direct;
                    emit_at(target, part.id, amount * target_factor)?;
                    for &unit in &enemies[1..] {
                        emit_at(
                            unit,
                            part.id,
                            amount * self.cleave.secondary(p.slayer.as_ref(), unit, now),
                        )?;
                    }
                }
            }
        }
        // Only foreground attacks cleave. In particular Unhinged never
        // spends a charge or copies its Bloodthirst/Bloodbath.
        let mut copy_scale = [fraction; 4];
        if let Some(hero) = &p.slayer {
            for (factor, &unit) in copy_scale.iter_mut().zip(copies) {
                *factor *= self.cleave.secondary(Some(hero), unit, now);
            }
        }
        let mut emit = |id, amount| {
            emit_at(target, id, amount * target_factor)?;
            if matches!(
                id,
                23881 | 335096 | 96103 | 85384 | 335098 | 335100 | 280849 | 163558
            ) {
                for (&unit, factor) in copies.iter().zip(copy_scale) {
                    emit_at(unit, id, amount * factor)?;
                }
            }
            Ok(())
        };
        if let Some(exec) = &p.execute {
            let clock = fast.map_or(exec.clock, |buff| buff.execute);
            if executing {
                self.bleeds.execute(now)?;
                if wounds.has_deep_wounds() && !copies.is_empty() {
                    self.cleave
                        .apply_wound(wounds, now, cleave::Wound::Deep, copies)?;
                }
                let spent = self.execute.cast(exec, clock, now, &mut self.rage);
                p.spend_rage(&mut self.rotation, now, spent);
                self.gain(exec.gain * if empowered { p.swing_bonus } else { 1. });
                let (expected, execution_bonus) = p
                    .slayer
                    .as_ref()
                    .map_or((common.critical.expected(crit), 1.), |plan| {
                        self.slayer.execute_factors(plan, crit)
                    });
                for hand in &exec.hands {
                    emit(
                        hand.id,
                        hand.base * expected * (1. + active * mastery) * execution_bonus,
                    )?;
                }
                // Both hands hit the same secondary targets before spending one stack.
                if p.cleave.is_some() {
                    self.cleave.consume(now);
                }
            }
            if special {
                self.execute.special(exec, clock, now, &mut self.rng)?;
            }
        }
        if let Some(plan) = &p.slayer {
            // Strike-eligible impacts in sc_warrior.cpp. Rampage checks
            // only its fourth strike, Bloodbath does not inherit Bloodthirst.
            let eligible = match strike {
                Some(StrikeFamily::RagingBlow) => 2,
                Some(StrikeFamily::Bloodthirst) if !empowered => 1,
                _ => usize::from(executing),
            };
            for _ in 0..eligible {
                if let Some((base, trigger)) = self.slayer.attempt(plan, now, &mut self.rng)? {
                    if trigger {
                        self.execute.trigger(p.execute.as_ref().unwrap(), now);
                    }
                    emit(445579, base * damage_factor(empowered))?;
                }
            }
        }
        let mut reap = None;
        if executing && self.execute.consume(now) {
            if let Some(plan) = &p.slayer {
                if let Some(base) =
                    self.slayer
                        .on_sudden_execute(plan, now, &mut self.storm.ready, &mut self.rng)
                {
                    let area = if let Some(rule) = &p.cleave {
                        rule.reap.scale(enemies.len())?.at(0)
                    } else {
                        1.
                    };
                    let hit = base * damage_factor(empowered) * area;
                    emit(446005, hit)?;
                    if multi {
                        reap = Some((plan, hit * physical * scale.strike(446005) * p.dual));
                    }
                }
            }
        }
        let b = &p.blows;
        self.rotation.rb_factor = if now < self.hack_until {
            b.hack_factor
        } else {
            1.
        };
        self.rotation.rb_critical = b.critical_bonus;
        if let Some(plan) = &b.opportunist {
            if self.opportunity.up(now) {
                self.rotation.rb_factor *= plan.direct;
                self.rotation.rb_critical *= plan.critical;
            }
        }
        if matches!(strike, Some(StrikeFamily::Bloodthirst)) {
            self.blood_hit(now, empowered)?;
        }
        let blood_crit = self.rotation.sampled_crit;
        self.rotation.impacts(now, strike, None, &mut emit)?;
        if let Some((hero, amount)) = reap {
            self.cleave.reap(hero, now, &enemies[1..], amount, out)?;
        }
        if p.cleave.is_some() && strike.is_some() {
            if empowered && matches!(strike, Some(StrikeFamily::Bloodthirst)) {
                self.cleave
                    .apply(now, copies, &common.abandon.as_ref().unwrap().bleed.ticks)?;
            }
            self.cleave.consume(now);
        }
        if let Some(StrikeFamily::RagingBlow) = strike {
            self.hack_until = 0;
            let index = usize::from(empowered);
            self.blows[index] += 1;
            let [base, up] = b.reset[index];
            if base > 0. {
                // A reset is evidence about Enrage. Condition the distribution
                // on the sampled result before it affects future choices.
                let chance = base + (up - base) * self.rotation.enraged(now);
                let refund = self.rng.roll(chance);
                if let Some(plan) = &b.opportunist {
                    self.opportunity.consume(plan, now, refund);
                }
                if refund {
                    self.rotation.rb.refund(1);
                    if let Some(surge) = p.speed.as_ref().and_then(|s| s.surge.as_ref()) {
                        self.speed.surge_end = now + surge.duration;
                        self.update_speed(now)?;
                    }
                }
                if base != up {
                    for (end, mass) in &mut self.rotation.states {
                        let conditional = if *end > now { up } else { base };
                        *mass *= if refund {
                            conditional / chance
                        } else {
                            (1. - conditional) / (1. - chance)
                        };
                    }
                }
            }
        }
        if let Some(skill) = strike {
            let family = usize::from(matches!(skill, StrikeFamily::RagingBlow));
            self.gain(p.gain[family] * if empowered { p.ability_bonus } else { 1. });
        }
        if THANE && special {
            let result = hero.as_deref_mut().unwrap().resolve(
                now,
                before_cast,
                empowered,
                strike,
                rampage,
                odyn_cast,
                executing,
                blood_crit,
                (common.bt_crit + crit - base_crit).min(1.),
                &mut self.rng,
            )?;
            if result.reset {
                self.rotation.bt = now;
            }
            self.gain(result.rage);
            if let Some((base, bonus)) = result.lightning {
                out.emit(Event {
                    source: 0,
                    target,
                    kind: Kind::Damage,
                    spell: 435791,
                    amount: base
                        * (1. + crit * common.critical.bonus() * bonus)
                        * (1. + active * mastery)
                        * scale.main
                        * vers
                        * p.vulnerability.magic
                        * p.dual,
                })?;
            }
        }
        if rampage && p.refund_chance > 0. && self.rng.roll(p.refund_chance) {
            let refund = cost * p.refund_pct / 100.;
            self.gain(refund);
            self.refunded += refund;
        }
        if rampage || odyn_cast {
            self.rotation.states.clear();
            self.rotation.states.push((now + p.common.enrage, 1.));
        }
        if rampage || odyn_cast || matches!(strike, Some(StrikeFamily::Bloodthirst)) {
            self.observe_enrage(now)?;
        }
        if special {
            self.rotation.gcd = now + gcd + self.rng.delay(5, 1, 0, 50);
        }
        while let Some(i) = self.pending.pop_due(now)? {
            let part = if i < p.parts.len() {
                &p.parts[i]
            } else {
                &p.whirlwind.parts[i - p.parts.len()]
            };
            if i == p.parts.len() {
                eligible = true;
                self.bleeds.rend(wounds, now, cadence)?;
                if multi && wounds.has_rend() {
                    self.cleave.apply_wound(
                        wounds,
                        now,
                        cleave::Wound::Rend(cadence),
                        &enemies[1..],
                    )?;
                }
            }
            if i == 0
                && b.hack_chance > 0.
                && self.hack_ready <= now
                && self.rng.roll(b.hack_chance)
            {
                // SimC resets both aliases, each refunding one charge.
                self.rotation.rb.refund(2);
                self.hack_ready = now + b.hack_icd;
                self.hack_until = now + b.hack_duration;
            }
            let factor = common.critical.expected(crit)
                * (1. + mastery * self.rotation.enraged(now))
                * target_factor;
            if i == 3 {
                if let Some(f) = &mut self.speed.frenzy {
                    f.schedule(now + self.rng.delay(30, 5, 1, 100))?;
                }
                if let Some(plan) = &p.slayer {
                    if let Some((base, trigger)) = self.slayer.attempt(plan, now, &mut self.rng)? {
                        if trigger {
                            self.execute.trigger(p.execute.as_ref().unwrap(), now);
                        }
                        out.emit(Event {
                            source: 0,
                            target,
                            kind: Kind::Damage,
                            spell: 445579,
                            amount: physical * base * factor * scale.main * p.dual,
                        })?;
                    }
                }
            }
            // The four Rampage children evaluate the aura on impact.
            let wrath = if i < p.parts.len() {
                p.execute
                    .as_ref()
                    .map_or(1., |plan| self.execute.rampage_factor(plan, now))
            } else {
                1.
            };
            let bonus = if i < p.parts.len() {
                p.berserk
                    .as_ref()
                    .map_or(1., |b| b.damage[usize::from(empowered)])
            } else {
                1.
            };
            let aoe = if i >= p.parts.len() {
                p.whirlwind.factor(enemies.len(), enemies.len())?
            } else {
                1.
            };
            // On the checked Thane opener the first Rampage child lands
            // after the potion at 0 ms. Charge and the white hit precede it.
            let scale = if THANE && now == 0 {
                p.potion.as_ref().unwrap().scale(0, None, false)
            } else {
                scale
            };
            let amount = part.base
                * aoe
                * scale.strike(part.id)
                * bonus
                * wrath
                * p.dual
                * (1.
                    + crit
                        * common.critical.bonus()
                        * if i >= p.parts.len() {
                            p.ww_critical
                        } else {
                            1.
                        })
                * (1. + mastery * self.rotation.enraged(now))
                * target_factor;
            let event = Event {
                source: 0,
                target,
                kind: Kind::Damage,
                spell: part.id,
                amount: physical * amount,
            };
            out.emit(event)?;
            if let Some(rule) = &p.cleave {
                let (others, copy) = if i >= p.parts.len() {
                    (&enemies[1..], 1.)
                } else {
                    self.cleave.copies(rule, now, enemies)
                };
                for &id in others {
                    out.emit(Event {
                        target: id,
                        amount: event.amount
                            * copy
                            * self.cleave.secondary(p.slayer.as_ref(), id, now)
                            / target_factor,
                        ..event
                    })?;
                }
                if i + 1 == p.parts.len() {
                    self.cleave.consume(now);
                    if let Some(hero) = p.slayer.as_ref().filter(|_| rule.improved) {
                        let primary = self.slayer.target(hero, now);
                        if let Some(hit) =
                            self.slayer
                                .on_rampage(hero, now, 1 + others.len(), &mut self.rng)
                        {
                            let damage = hit * physical * factor / target_factor
                                * p.dual
                                * scale.main
                                * rule.reap.scale(enemies.len())?.at(0);
                            out.emit(Event {
                                spell: 446005,
                                amount: damage * primary,
                                ..event
                            })?;
                            self.cleave.reap(hero, now, &enemies[1..], damage, out)?;
                        }
                    }
                }
            }
        }
        // A single chance per driver per timestamp. Direct attacks and
        // new auras are eligible, white swings and periodic ticks alone are not.
        let direct = weapon_event || special || background.is_some();
        if let Some(z) = &mut self.zuljan {
            if landed || direct {
                let haste = 1. / p.speed.as_ref().unwrap().clocks[self.speed.index].multiplier;
                let mul = vers
                    * common
                        .critical
                        .expected((base_crit + self.rotation.jade_crit(now)).min(1.));
                z.attack_pack(now, haste, w.linear_boss_percent(now), mul, enemies)?;
            }
        }
        if let (Some(rule), Some(u)) = (&p.ulatek, &mut self.ulatek) {
            if landed || direct {
                let haste = 1. / p.speed.as_ref().unwrap().clocks[self.speed.index].multiplier;
                let mul = vers
                    * common
                        .critical
                        .expected((base_crit + self.rotation.jade_crit(now)).min(1.));
                u.attempt(now, haste, rule.damage * mul, 5.)?;
            }
        }
        if let Some(keeper) = &mut self.keeper {
            if landed || direct || item_hit || poison_hit {
                keeper.attempt(now)?;
            }
        }
        weapon_event |= item_hit;
        if self.mastery_proc.is_some()
            || self.haste_proc.is_some()
            || self.hunt_proc.is_some()
            || self.gaze.is_some()
            || self.rite.is_some()
            || self.mid2.is_some()
        {
            weapon_event |= special
                || background.is_some()
                || self.execute.procs != before.3
                || self.rotation.reck_until != before.4
                || (self.speed.wild_end != before.0 && self.speed.wild_end != Ms::MAX)
                || (self.speed.surge_end != before.1 && self.speed.surge_end != Ms::MAX)
                || (self.speed.euphoria_end != before.2 && self.speed.euphoria_end != Ms::MAX);
            if weapon_event {
                if let (Some(rule), Some(rite)) = (&p.rite, &mut self.rite) {
                    let ratings = self
                        .ritual
                        .as_ref()
                        .map_or(rule.ratings, |r| r.ratings(now, rule.ratings));
                    let ratings = if let Some(a) = &self.mid2 {
                        std::array::from_fn(|i| ratings[i] + crate::mid2::delta(i, a.coord(now, i)))
                    } else {
                        ratings
                    };
                    if rite.attempt(now, ratings, rule.amount)? {
                        self.speed.enchant_end = rite.ends[1];
                        self.update_speed(now)?;
                    }
                }
                if let Some(proc) = &mut self.mastery_proc {
                    proc.attempt(p.enchants.mastery.unwrap(), now)?;
                }
                if let Some(proc) = &mut self.haste_proc {
                    if proc.attempt(p.enchants.haste.unwrap(), now)? {
                        self.speed.enchant_end = proc.end;
                        self.update_speed(now)?;
                    }
                }
            }
        }
        if let Some(ritual) = &mut self.ritual {
            if (eligible || landed || direct || item_hit) && ritual.attempt(now)? {
                self.speed.ritual_end = ritual.ends[1];
                self.update_speed(now)?;
            }
        }
        if let Some(a) = &mut self.mid2 {
            if weapon_event {
                a.attempt(now)?;
            }
            if let Some(r) = &mut a.rune {
                if (weapon_event || eligible || tick)
                    && r.attempt(
                        now,
                        direct
                            || item_hit
                            || tick
                            || self.bleeds.next() == now
                            || eligible && !stack_event,
                    )?
                {
                    // Fire and Lingering cannot crit.
                    out.emit(Event {
                        source: 0,
                        target,
                        kind: Kind::Damage,
                        spell: 1286970,
                        amount: crate::MID2.fire * p.rune_factor * vers * p.vulnerability.magic,
                    })?;
                }
            }
            let gear = a.coord(now, 1);
            if gear != self.speed.gear {
                self.speed.gear = gear;
                self.update_speed(now)?;
            }
        }
        let darkness_end = if THANE {
            let hero = hero.unwrap();
            if (landed
                || direct
                || eligible
                || self.execute.procs != before.3
                || self.rotation.reck_until != before.4)
                && hero.attempt_darkness(now)?
            {
                self.speed.gear = 1;
                self.update_speed(now)?;
            }
            hero.expiry(now)
        } else {
            Ms::MAX
        };
        // The action pass already ran. A late haste proc can truncate the
        // final millisecond of a queued cooldown (MID1, seed 7700782,
        // trial 8418). Wake on the next tick without moving the cooldown.
        if self.queued.is_some() && self.rotation.gcd <= now {
            self.rotation.gcd = now + 1;
        }
        let next = self
            .rotation
            .gcd
            .min(self.swings[0])
            .min(self.swings[1])
            .min(self.pending.next_event().unwrap_or(Ms::MAX));
        let next = self
            .odyn
            .as_ref()
            .and_then(|o| o.ticks.next_tick())
            .map_or(next, |t| t.min(next));
        let next = if p.cleave.is_some() {
            next.min(self.cleave.next())
        } else {
            next
        };
        let next = if self.ancestral_stat == Some(1) && now < crate::maghar::DURATION_MS {
            next.min(if now == 0 {
                1
            } else {
                crate::maghar::DURATION_MS
            })
        } else {
            next
        };
        let next = self.contact.as_ref().map_or(next, |c| next.min(c.next()));
        let next = self.mid2.as_ref().map_or(next, |a| next.min(a.next(now)));
        let next = self.keeper.as_ref().map_or(next, |k| next.min(k.next()));
        let next = self.ulatek.as_ref().map_or(next, |u| next.min(u.next()));
        let next = self.berserk.as_ref().map_or(next, |b| next.min(b.next()));
        self.deadlines = self.next_deadlines();
        let next = next
            .min(self.deadlines.speed)
            .min(self.deadlines.bleed)
            .min(self.deadlines.storm)
            .min(self.deadlines.poison)
            .min(darkness_end);
        let event = self.rotation.finish(now, w, next)?;
        let until = event.unwrap_or(w.end).min(w.end);
        if focus > 0 {
            self.keeper_ms += until - now;
        }
        if let Some(a) = &mut self.mid2 {
            a.legs.account(now, until);
            a.neck.account(now, until);
            if let Some(r) = &mut a.rune {
                r.account(now, until);
            }
        }
        if let Some(u) = &mut self.ulatek {
            u.account(now, until);
        }
        if self.berserk.as_ref().is_some_and(|b| b.active()) {
            self.berserk_ms += until - now;
        }
        if self.speed.frenzy.as_ref().is_some_and(|s| s.active() > 0) {
            self.frenzy_ms += until - now;
        }
        if self.speed.euphoria_end != Ms::MAX {
            self.euphoria_ms += until - now;
        }
        if self.speed.surge_active {
            self.surge_ms += until - now;
        }
        if self.speed.wild_active {
            self.wild_ms += until - now;
        }
        if let (Some(rule), Some(insight)) = (&p.lining, &mut self.insight) {
            eligible |= rampage
                || blade
                || executing
                || odyn_cast
                || background.is_some()
                || matches!(strike, Some(StrikeFamily::Bloodthirst))
                || before
                    != (
                        self.speed.wild_end,
                        self.speed.surge_end,
                        self.speed.euphoria_end,
                        self.execute.procs,
                        self.rotation.reck_until,
                    );
            insight.finish(rule, now, until, eligible)?;
        }
        if let Some(rite) = &mut self.rite {
            rite.account(now, until);
        }
        if let Some(heart) = &mut self.heart {
            heart.finish(now, until, landed || direct)?;
        }
        if let Some(gaze) = &mut self.gaze {
            gaze.finish(now, until, weapon_event || eligible || landed, direct)?;
        }
        if let Some((_, hunt)) = &mut self.hunt_proc {
            if weapon_event || eligible {
                hunt.hunt(now)?;
            }
            hunt.account(now, until);
        }
        for proc in [&mut self.haste_proc, &mut self.mastery_proc]
            .into_iter()
            .flatten()
        {
            proc.account(now, until);
        }
        self.execute.finish(now, until);
        self.opportunity.finish(now, until);
        self.slayer.finish(now, until);
        self.slayer.advance(until)?;
        self.hack_ms += self
            .hack_until
            .min(event.unwrap_or(w.end))
            .min(w.end)
            .saturating_sub(now);
        Ok(event)
    }
}

#[test]
fn shared_timer_matches_simc_trace() {
    // SimC writes charges before the random refund, not the result of the roll.
    // Keep both possibilities until a later cast or completion distinguishes them.
    let mut total = 0;
    for (mask, entries) in [(0, vec![]), (5, vec![(112259, 1), (112276, 1)])] {
        let plan = RagePlan::with_talents(
            CombatStats::probe(),
            868.,
            [Weapon {
                speed_ms: 3600,
                average: 335.5,
            }; 2],
            &entries,
        )
        .unwrap();
        let mut r = plan.common.start();
        let mut possible = vec![r.rb.clone()];
        let mut seen = [0; 2];
        for line in include_str!("../../tests/charge_trace.csv").lines().skip(1) {
            let f: Vec<_> = line.split(',').collect();
            let num = |n: usize| f[n].parse::<u64>().unwrap();
            if num(0) != mask {
                continue;
            }
            let now = num(1);
            let mut candidates = vec![];
            for pool in possible.drain(..) {
                r.rb = pool;
                if mask == 5
                    && (r.rb.next_recharge().is_some_and(|t| t <= now) != (f[2] == "recharge"))
                {
                    continue;
                }
                if f[2] == "recharge" && r.rb.next_recharge() != Some(now) {
                    continue;
                }
                r.rb.advance(now).unwrap();
                match f[2] {
                    "refund" => {
                        assert_eq!(num(5), plan.blows.hack_icd);
                        r.rb.refund(2);
                    }
                    "recharge" => {
                        if u64::from(r.rb.available()) != num(3)
                            || r.rb.next_recharge().unwrap_or(0) != num(6)
                        {
                            continue;
                        }
                    }
                    "crushing_blow" | "raging_blow" => {
                        assert_eq!(num(4), u64::from(plan.common.rb_capacity));
                        assert_eq!(num(5), plan.common.rb_cd);
                        if r.rb.spend().is_err() || r.rb_ready() != num(6) {
                            continue;
                        }
                        // For single-charge skills SimC prints 1/1 even on cooldown.
                        if mask == 5 {
                            if u64::from(r.rb.available()) != num(3) {
                                continue;
                            }
                            candidates.push(r.rb.clone());
                            r.rb.refund(1);
                        }
                    }
                    _ => panic!(),
                }
                candidates.push(r.rb.clone());
            }
            candidates.sort_by_key(|p| (p.available(), p.next_recharge()));
            candidates.dedup_by_key(|p| (p.available(), p.next_recharge()));
            assert!(!candidates.is_empty(), "{line}");
            possible = candidates;
            if f[2].ends_with("_blow") {
                seen[usize::from(f[2] == "crushing_blow")] += 1;
            }
            total += 1;
        }
        assert!(seen.iter().all(|n| *n > 0));
    }
    assert_eq!(total, 46);
}

#[test]
fn consecutive_rampages_keep_the_first_cast_tail() {
    use retail_combat::{Encounter, Phase};
    struct Trace(Vec<(Ms, u32)>);
    impl Sink for Trace {
        fn record(&mut self, now: Ms, e: Event) {
            if [184707, 184709, 201364, 201363].contains(&e.spell) {
                self.0.push((now, e.spell));
            }
        }
    }
    let mut stats = CombatStats::probe();
    stats.haste = 1.;
    let plan = RagePlan::prepare(
        stats,
        868.,
        [Weapon {
            speed_ms: 3600,
            average: 335.5,
        }; 2],
    )
    .unwrap();
    let mut actor = plan.start(12, 0);
    // Previous Rampage began 750 ms before the next GCD.
    for i in [2, 3] {
        actor
            .pending
            .schedule(plan.parts[i].delay - 750, i)
            .unwrap();
    }
    actor.rage = 100.;
    let mut trace = Trace(vec![]);
    Encounter::new(vec![Phase {
        duration: 901,
        enemies: vec![1],
        moving: false,
        in_melee: true,
    }])
    .unwrap()
    .run(&mut actor, &mut trace)
    .unwrap();
    assert_eq!(
        trace.0,
        [
            (0, 184707),
            (150, 201364),
            (150, 201363),
            (300, 184709),
            (900, 201364),
            (900, 201363)
        ]
    );
}
