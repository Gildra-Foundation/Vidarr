//! Controlled Marksmanship and the supported subset of native Sentinel ST.
//! Supports level-344 Venomcursed Critical Strike. No pet or queue latency.
mod accessories;
pub use accessories::Accessories;
pub mod batch;
mod chakram;
mod class;
mod explosive;
mod finish;
mod hero;
mod mark;
mod omnium;
mod passives;
mod storm;
mod tier;
mod trueshot;
mod venom;
mod volley;
use crate::Lifetime;
use retail_combat::{
    charges::Pool,
    periodic::PulseTrain,
    stacks::{StackRule, TimedStacks},
    trials::{ProcStream, Stream},
};
use trueshot::Trueshot;

struct Rapid {
    mark: Option<(Ms, f64)>,
    quiver: f64,
    focus_fire: Option<(Ms, f64)>,
    tick: Shot,
    interval: Ms,
    count: u32,
    cooldown: Ms,
    gain: f64,
    reduction: Ms,
}

const AIMED: u32 = 19434;

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Sentinel {
    runes: bool,
    class: class::Class,
    hero: hero::Hero,
    critical: bool,
    rapid: bool,
    take_aim: bool,
    rapid_mark: bool,
    explosive: bool,
    detonation: bool,
    unstable: bool,
    kill: bool,
    quick: bool,
    volley: bool,
    salvo: bool,
    vision: bool,
    bullet: bool,
    pierce: bool,
    volume: bool,
    frenzy: bool,
    bullseye: bool,
    master: bool,
    no_scope: bool,
    unload: bool,
    lock: bool,
    trueshot: bool,
    tensile: bool,
    calling: bool,
    focused: bool,
    surging: bool,
    fire: bool,
    quiver: bool,
    passives: passives::Passives,
}

impl Sentinel {
    pub fn channels(self) -> bool {
        self.rapid
    }

    /// Allow only the checked subset, including grants and the hero selector.
    pub fn decode(code: &str) -> Result<Self, Error> {
        let build = crate::loadout::decode_simc(254, code).map_err(|_| Error::Unsupported)?;
        Self::from_loadout(&build)
    }
    pub fn from_simc_profile(profile: &str) -> Result<Self, Error> {
        let build =
            crate::loadout::from_simc_profile(254, profile).map_err(|_| Error::Unsupported)?;
        Self::from_loadout(&build)
    }
    fn from_loadout(build: &crate::loadout::Loadout) -> Result<Self, Error> {
        let (candidate, gaps) = Self::partition(build);
        if !gaps.unsupported.is_empty() || !gaps.missing.is_empty() {
            return Err(Error::Unsupported);
        }
        candidate.checked()
    }

    /// Report exact entry/rank gaps with the same parser used for combat.
    /// This does not bypass the separate combination restrictions.
    pub fn coverage(build: &crate::loadout::Loadout) -> crate::loadout::Coverage {
        Self::partition(build).1
    }
    fn partition(build: &crate::loadout::Loadout) -> (Self, crate::loadout::Coverage) {
        let mut entries: Vec<_> = build
            .active
            .iter()
            .map(|x| (x.talent().entry, x.rank()))
            .collect();
        let hero = hero::Hero::take(&mut entries);
        let class = class::Class::take(&mut entries);
        let passives = passives::Passives::take(&mut entries);
        let mut take = |id| {
            if let Some(i) = entries.iter().position(|&x| x == (id, 1)) {
                entries.swap_remove(i);
                true
            } else {
                false
            }
        };
        let runes = omnium::ENTRIES.iter().all(|id| {
            build
                .active
                .iter()
                .any(|a| a.talent().entry == *id && a.rank() == 1)
        });
        if runes {
            for id in omnium::ENTRIES {
                take(id);
            }
        }
        let plan = Self {
            runes,
            critical: take(128375),
            rapid: take(128383),
            take_aim: take(137058),
            no_scope: take(137375),
            unload: take(128609),
            lock: take(132193),
            trueshot: take(128367),
            tensile: take(128388),
            calling: take(128379),
            focused: take(128716),
            surging: take(128717),
            fire: take(128401),
            quiver: take(128372),
            explosive: take(137378),
            detonation: take(137377),
            unstable: take(137635),
            kill: take(135713),
            quick: take(128397),
            volley: take(128376),
            salvo: take(128381),
            vision: take(132194),
            bullet: take(128384),
            pierce: take(128386),
            volume: take(132195),
            frenzy: take(128406),
            bullseye: take(128407),
            master: take(128396),
            rapid_mark: take(137056),
            passives,
            class,
            hero,
        };
        // Tenacious changes maximum health only. These fixed-time damage
        // controls have no incoming damage or player health based actions.
        take(128408);
        let missing = [117573, 123345, 126488, 128399, 128404]
            .into_iter()
            .filter(|&id| !take(id))
            .collect();
        let mut unsupported = entries.into_iter().map(|(id, _)| id).collect::<Vec<_>>();
        unsupported.sort_unstable();
        (
            plan,
            crate::loadout::Coverage {
                missing,
                unsupported,
            },
        )
    }
    fn checked(self) -> Result<Self, Error> {
        if self.runes
            && !(self.hero.radiant
                && self.hero.armaments
                && self.hero.storm
                && self.hero.moon
                && self.master
                && self.bullseye)
        {
            return Err(Error::Unsupported);
        }
        if ((self.bullseye || self.master || self.hero.stars) && !self.frenzy)
            || (self.frenzy && !self.volume)
            || (self.volume && self.passives.small != 2)
            || (self.passives.small > 0 && !self.pierce)
            || (self.pierce && !self.bullet)
            || (self.bullet && !self.vision)
            || (self.vision && !self.salvo)
            || (self.salvo && !self.volley)
            || (self.volley && !self.quick)
            || (self.quick && !self.kill)
            || (self.kill
                && !(self.unstable
                    && self.detonation
                    && !self.critical
                    && !self.calling
                    && self.unload))
        {
            return Err(Error::Unsupported);
        }
        if self.quiver && !(self.focused && self.surging) {
            return Err(Error::Unsupported);
        }
        if self.fire && !self.surging {
            return Err(Error::Unsupported);
        }
        if ((self.detonation || self.unstable) && !self.explosive)
            || (self.explosive && !(self.rapid_mark && self.tensile && self.fire))
        {
            return Err(Error::Unsupported);
        }
        if (self.focused || self.surging) && !self.calling && !(self.rapid_mark && self.tensile) {
            return Err(Error::Unsupported);
        }
        if (self.passives.aim_rank > 0 && !self.take_aim)
            || (self.rapid_mark && self.passives.aim_rank != 2)
        {
            return Err(Error::Unsupported);
        }
        if self.calling && !self.tensile {
            return Err(Error::Unsupported);
        }
        if self.tensile && !self.trueshot {
            return Err(Error::Unsupported);
        }
        if (self.hero.chakram && !self.trueshot) || (self.hero.radiant && !self.hero.chakram) {
            return Err(Error::Unsupported);
        }
        if self.trueshot && !self.lock {
            return Err(Error::Unsupported);
        }
        if self.lock && !(self.no_scope && self.unload) {
            return Err(Error::Unsupported);
        }
        if (self.no_scope || self.unload) && !self.take_aim {
            return Err(Error::Unsupported);
        }
        if (self.take_aim && !self.rapid) || (self.rapid && !self.critical && !self.rapid_mark) {
            return Err(Error::Unsupported);
        }
        Ok(self)
    }
}

#[derive(Clone, Copy)]
struct Preparation {
    cost: f64,
    cast: Ms,
}
struct Bulletstorm {
    duration: Ms,
    factor: f64,
    stacks: u16,
}
// Keep the selected action while waiting for its cooldown. Higher-priority
// actions entering the queue window during that wait cannot steal its slot.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Queued {
    Aimed,
    Kill,
    Volley,
    Trueshot,
    Rapid,
}

struct Aimed {
    shot: Shot,
    preparation: [Preparation; 2],
    charges: Pool,
    reduction: Ms,
    precise_duration: Ms,
    bullet: Option<Bulletstorm>,
    focused: Ms,
    surging: f64,
    mark_duration: Ms,
    mark_chance: f64,
    moon_reduction: Ms,
    frenzy: f64,
    lunar: f64,
    mark_bonus: f64,
    lock: Option<(f64, Ms)>,
}

#[derive(Clone, Copy, PartialEq)]
enum Cast {
    Steady,
    Aimed,
}

use crate::{ratings::Ratings, spell, Cost, Op, Stats, Value};
use retail_combat::{pending::Pending, Actor, Error, Event, Kind, Ms, Output, Sink, Unit, Window};

const ARCANE: u32 = 185358;
const STEADY: u32 = 56641;

#[derive(Clone, Copy)]
struct Shot {
    spell: u32,
    rolls_mark: bool,
    buffed: bool,
    amount: f64,
    travel: Ms,
    gcd: Ms,
}

const KILL: u32 = 53351;
struct KillShot {
    shots: [Shot; 2],
    costs: [f64; 2],
    threshold: f64,
    cooldown: Ms,
}
pub struct Plan {
    accessories: Option<accessories::Factors>,
    set_reduction: Option<Ms>,
    venom: Option<Box<venom::Effect>>,
    runes: Option<omnium::Factors>,
    unnatural: Option<class::Unnatural>,
    finish: Option<finish::Finish>,
    kill: Option<KillShot>,
    volley: Option<volley::Volley>,
    storm: Option<storm::Storm>,
    chakram: Option<chakram::Chakram>,
    build: Option<Sentinel>,
    haste: f64,
    yards: f64,
    rapid: Option<Rapid>,
    explosive: Option<explosive::Explosive>,
    trueshot: Option<Trueshot>,
    batch: bool,
    aimed: Option<Aimed>,
    auto: Shot,
    swing: Ms,
    arcane: Shot,
    plain: Shot,
    unload_factor: Option<f64>,
    steady: Shot,
    cost: f64,
    gain: f64,
    cast: Ms,
    regen: f64,
    max_focus: f64,
}

/// Only races verified against the level-90 Marksmanship controls.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Race {
    Human,
    Dwarf,
}

/// Resolved effects carried by the archived MID2 Sentinel armor.
#[derive(Clone, Copy, Default)]
pub struct ArmorEffects {
    pub full_mail: bool,
    pub rings: [Option<u32>; 2],
    pub diamond_colors: u8,
    pub linings_331: u8,
    pub weapon_enchant: Option<u32>,
    pub accessories: Accessories,
}

impl Plan {
    /// Level 90 human, three-second bow, no other primary stats or buffs.
    /// Ratings are totals before The Human Spirit. Boss mitigation is 30%.
    pub fn human_bow(
        agility: u32,
        min_plus_max: u32,
        ratings: Ratings,
        yards: f64,
    ) -> Result<Self, Error> {
        Self::prepare(
            agility,
            min_plus_max,
            ratings,
            yards,
            None,
            Race::Human,
            ArmorEffects::default(),
        )
    }

    pub fn sentinel_bow(
        agility: u32,
        min_plus_max: u32,
        ratings: Ratings,
        yards: f64,
        build: Sentinel,
    ) -> Result<Self, Error> {
        Self::sentinel_bow_for(agility, min_plus_max, ratings, yards, build, Race::Human)
    }

    /// Equipment agility excludes base attributes. Ratings precede racial effects.
    pub fn sentinel_bow_for(
        agility: u32,
        min_plus_max: u32,
        ratings: Ratings,
        yards: f64,
        build: Sentinel,
        race: Race,
    ) -> Result<Self, Error> {
        Self::prepare(
            agility,
            min_plus_max,
            ratings,
            yards,
            Some(build),
            race,
            ArmorEffects::default(),
        )
    }

    fn prepare(
        agility: u32,
        min_plus_max: u32,
        ratings: Ratings,
        yards: f64,
        build: Option<Sentinel>,
        race: Race,
        armor: ArmorEffects,
    ) -> Result<Self, Error> {
        if !(1.0..=40.).contains(&yards) || min_plus_max == 0 {
            return Err(Error::Unsupported);
        }
        let hero = build.map(|b| b.hero).unwrap_or_default().effects()?;
        let class = build.map(|b| b.class).unwrap_or_default().factors()?;
        use crate::critical::CriticalDamage;
        let (race_id, rating, damage) = match race {
            Race::Human => (
                1,
                1. + crate::HUMAN_PERCENT / 100.,
                CriticalDamage::default(),
            ),
            Race::Dwarf => (3, 1., CriticalDamage::mountain()),
        };
        let damage = damage
            .with_rings(armor.rings)
            .and_then(|d| d.with_diamond(armor.diamond_colors))
            .map_err(|_| Error::Unsupported)?;
        let base =
            crate::ratings::Attributes::base(254, race_id).map_err(|_| Error::Unavailable)?;
        let mut multipliers = [rating; 4];
        multipliers[0] *= class.rating;
        let bonus = ratings
            .convert(multipliers)
            .map_err(|_| Error::InvalidAmount)?;
        let mail = if armor.full_mail {
            crate::MID2.hunter_mail
        } else {
            1.
        };
        let stats = Stats {
            effective_ap: ((f64::from(base.agility) + f64::from(agility)) * class.agility * mail)
                .floor()
                + f64::from(min_plus_max),
            mastery_points: 8. + bonus.mastery_points,
            ..Stats::default()
        };
        let get = |id| spell(id).ok_or(Error::Unavailable);
        let value = |id, idx, op| {
            let effect = get(id)?
                .effects()
                .find(|e| e.effect.index == idx)
                .ok_or(Error::Unavailable)?;
            match effect.evaluate(stats) {
                Ok(Value::Number(actual, x)) if actual == op => Ok(x),
                _ => Err(Error::Unavailable),
            }
        };
        let haste = (1. + bonus.haste) * class.haste;
        let modifiers = build.map(|b| b.passives).unwrap_or_default().modifiers()?;
        let crit = 0.10 + bonus.crit + class.crit;
        let critical = trueshot::Critical::new(crit, build.is_some_and(|b| b.pierce), damage)?;
        let common = (1. + bonus.damage_versatility) * (1. + crit.min(1.) * critical.bonus(0.));
        let extra = if build.is_some_and(|b| b.critical) {
            value(1277572, 1, Op::Flat)? / 100.
        } else {
            0.
        };
        let expected =
            |chance: f64| 1. + chance.min(1.) * modifiers.crit_bonus * critical.bonus(0.);
        let background = (1. + bonus.damage_versatility) * expected(crit);
        let multiplier = background * (1. + value(193468, 2, Op::Mastery)?);
        // A three-second bow contributes AP * 3 / 6 plus mean weapon damage.
        // Sniper Training only multiplies foreground shots.
        let mut auto = Shot {
            spell: 75,
            buffed: false,
            rolls_mark: false,
            amount: stats.effective_ap
                * 0.5
                * value(75, 1, Op::WeaponFraction)?
                * common
                * 0.70
                * class.auto,
            travel: (yards * 1000. / get(75)?.yards_per_second.ok_or(Error::Unavailable)?) as Ms,
            gcd: 0,
        };
        if modifiers.auto_crit != 0. || modifiers.auto_damage != 1. {
            auto.amount *= modifiers.auto_damage
                * (1. + (crit + modifiers.auto_crit).min(1.) * critical.bonus(0.))
                / (1. + crit.min(1.) * critical.bonus(0.));
        }
        let shot = |id, mitigation: f64| -> Result<Shot, Error> {
            let s = get(id)?;
            Ok(Shot {
                spell: id,
                buffed: false,
                rolls_mark: id == ARCANE,
                amount: value(id, 1, Op::Damage)?
                    * multiplier
                    * mitigation
                    * if id == AIMED { 1. } else { modifiers.direct },
                travel: (yards * 1000. / s.yards_per_second.ok_or(Error::Unavailable)?) as Ms,
                gcd: ((s.timing.gcd_ms.ok_or(Error::Unavailable)? as f64 / haste) as Ms).max(750),
            })
        };
        let Cost::Fixed {
            resource: "Focus",
            amount: cost,
            ..
        } = get(ARCANE)?.cost
        else {
            return Err(Error::Unavailable);
        };
        let cast =
            (get(STEADY)?.timing.cast_ms.ok_or(Error::Unavailable)? as f64 / haste).round() as Ms;
        let mut arcane = shot(ARCANE, 1.)?;
        let plain = Shot {
            spell: batch::PLAIN_ARCANE,
            buffed: false,
            rolls_mark: false,
            ..arcane
        };
        let unload_factor = if build.is_some_and(|b| b.unload) {
            Some(value(1277548, 1, Op::Fraction)?)
        } else {
            None
        };
        let mut cost = cost;
        let duration = |id| match get(id)?.timing.duration {
            Some(Lifetime::Finite(t)) => Ok(t),
            _ => Err(Error::Unavailable),
        };
        let aimed = if let Some(build) = build {
            let aimed = get(AIMED)?;
            let Cost::Fixed {
                resource: "Focus",
                amount,
                ..
            } = aimed.cost
            else {
                return Err(Error::Unavailable);
            };
            let charges = aimed.timing.charges.ok_or(Error::Unavailable)?;
            arcane.amount *= (value(260242, 1, Op::Multiplier)? + modifiers.precise + hero.arcane)
                * expected(crit + extra)
                / expected(crit);
            cost *= value(260242, 3, Op::Multiplier)?;
            // Each empowered impact supplies one independent mark opportunity.
            // Moon's Blessing changes the charge timeline on every successful mark.
            let (moon_bonus, moon_reduction) = if build.hero.moon {
                (
                    value(1253825, 1, Op::Flat)? / 100.,
                    (value(1253825, 2, Op::Seconds)? * 1000.).round() as Ms,
                )
            } else {
                (0., 0)
            };
            let cast = aimed.timing.cast_ms.ok_or(Error::Unavailable)? as f64 / haste;
            let normal = Preparation {
                cost: amount,
                cast: cast.round() as Ms,
            };
            let boosted = if build.tensile {
                Preparation {
                    cast: (cast * (1. - value(471366, 1, Op::Fraction)?)).round() as Ms,
                    cost: amount * (1. - value(471366, 2, Op::Fraction)?),
                }
            } else {
                normal
            };
            Some(Aimed {
                shot: shot(AIMED, 0.70 * modifiers.aimed * class.aimed)?,
                preparation: [normal, boosted],
                charges: Pool::new(charges.count, (charges.recharge_ms as f64 / haste) as Ms)?,
                reduction: (value(STEADY, 2, Op::Seconds)? * 1000.).round() as Ms,
                focused: if build.focused {
                    (value(378767, 1, Op::Seconds)? * 1000.).round() as Ms
                } else {
                    0
                },
                surging: if build.surging {
                    value(391559, 3, Op::Fraction)?
                } else {
                    0.
                },
                precise_duration: duration(260242)?,
                bullet: if build.bullet {
                    let buff = get(389020)?;
                    if buff.max_stacks != Some(1) {
                        return Err(Error::Unavailable);
                    }
                    let factor = buff
                        .effects()
                        .find(|e| e.effect.index == 1)
                        .and_then(|e| e.amount_factor(aimed, false))
                        .ok_or(Error::Unavailable)?;
                    let stacks = if build.volume {
                        let volume = get(471428)?;
                        let extra = volume
                            .effects()
                            .find(|e| e.effect.index == 1 && e.effect.targets.contains(&389020))
                            .ok_or(Error::Unavailable)?;
                        if extra.effect.op != Op::Flat || extra.raw() != 1. {
                            return Err(Error::Unavailable);
                        }
                        1 + extra.raw() as u16
                    } else {
                        1
                    };
                    Some(Bulletstorm {
                        duration: duration(389020)?,
                        factor,
                        stacks,
                    })
                } else {
                    None
                },
                lock: if build.lock {
                    Some((value(194595, 1, Op::Fraction)?, duration(194594)?))
                } else {
                    None
                },
                mark_duration: duration(1253601)?,
                mark_chance: value(1219616, 1, Op::Fraction)? + moon_bonus,
                moon_reduction,
                lunar: hero.lunar,
                frenzy: if build.frenzy {
                    value(470943, 1, Op::Fraction)?
                } else {
                    0.
                },
                mark_bonus: value(1253601, 1, Op::Multiplier)? - 1. + modifiers.mark + hero.talons,
            })
        } else {
            None
        };
        let rapid = if let Some(build) = build.filter(|b| b.rapid) {
            let channel = get(257044)?;
            let period = channel
                .effects
                .iter()
                .find(|e| e.index == 2)
                .ok_or(Error::Unavailable)?
                .period;
            let tick = get(257045)?;
            let mut count = value(257044, 1, Op::Flat)?;
            let mut period = period;
            if build.quick {
                count += value(459794, 4, Op::Flat)?;
                period *= value(459794, 1, Op::Multiplier)?;
            }
            if !(2.0..=u32::MAX as f64).contains(&count) || count.fract() != 0. {
                return Err(Error::Unavailable);
            }
            let (factor, reduction) = if build.take_aim {
                (
                    value(1273132, 1, Op::Multiplier)?,
                    (1000. * value(1273132, 2, Op::Seconds)?).round() as Ms,
                )
            } else {
                (1., 0)
            };
            Some(Rapid {
                mark: if build.rapid_mark {
                    Some((
                        duration(1301098)?,
                        value(1301098, 1, Op::Multiplier)? - 1.
                            + modifiers.rapid_mark
                            + hero.talons,
                    ))
                } else {
                    None
                },
                quiver: if build.quiver {
                    value(473523, 2, Op::Fraction)?
                } else {
                    0.
                },
                focus_fire: if build.fire {
                    Some((duration(1277549)?, value(1277549, 1, Op::Multiplier)?))
                } else {
                    None
                },
                tick: Shot {
                    spell: tick.id,
                    buffed: false,
                    rolls_mark: false,
                    amount: value(tick.id, 1, Op::Damage)?
                        * factor
                        * multiplier
                        * 0.70
                        * modifiers.rapid
                        * modifiers.direct
                        * if build.surging {
                            value(391559, 1, Op::Multiplier)?
                        } else {
                            1.
                        }
                        * if build.quiver {
                            value(473523, 1, Op::Multiplier)?
                        } else {
                            1.
                        },
                    travel: (yards * 1000. / tick.yards_per_second.ok_or(Error::Unavailable)?)
                        as Ms,
                    gcd: ((channel.timing.gcd_ms.ok_or(Error::Unavailable)? as f64 / haste) as Ms)
                        .max(750),
                },
                interval: (period * 1000. / haste).round() as Ms,
                count: count as u32,
                cooldown: channel.timing.cooldown_ms.ok_or(Error::Unavailable)?,
                gain: value(263585, 1, Op::Resource)?,
                reduction,
            })
        } else {
            None
        };
        let trueshot = if let Some(b) = build.filter(|b| b.trueshot) {
            let mut t = Trueshot::new(
                haste,
                critical,
                b.vision,
                extra,
                modifiers.auto_crit,
                modifiers.crit_bonus,
                if b.calling {
                    value(260404, 1, Op::Flat)?
                } else {
                    0.
                },
            )?;
            t.duration = t
                .duration
                .checked_add(hero.duration)
                .filter(|d| *d < t.cooldown)
                .ok_or(Error::Duration)?;
            Some(t)
        } else {
            None
        };
        let finish = build
            .filter(|b| b.bullseye || b.master || b.hero.stars || b.hero.armaments)
            .map(|b| {
                finish::Finish::new(
                    b,
                    class.unnatural,
                    crit,
                    modifiers.auto_crit,
                    modifiers.crit_bonus,
                    trueshot.as_ref().ok_or(Error::Unavailable)?,
                )
            })
            .transpose()?;
        if armor.accessories != Accessories::None
            && !(build.is_some_and(|b| b.runes) && trueshot.is_some())
        {
            return Err(Error::Unsupported);
        }
        Ok(Self {
            accessories: accessories::Factors::new(
                armor.accessories,
                f64::from(base.agility) + f64::from(agility),
                class.agility * mail,
                f64::from(min_plus_max),
            ),
            set_reduction: None,
            venom: None,
            build,
            runes: if build.is_some_and(|b| b.runes) {
                Some(omnium::Factors::new(
                    ratings,
                    multipliers,
                    crit,
                    1. + bonus.damage_versatility,
                    armor.weapon_enchant,
                )?)
            } else {
                None
            },
            finish,
            unnatural: class.unnatural,
            haste,
            yards,
            rapid,
            chakram: build
                .filter(|b| b.hero.chakram)
                .map(|b| {
                    chakram::Chakram::new(
                        b.hero,
                        hero.chakram_extension,
                        value(chakram::DAMAGE, 1, Op::Damage)?
                            * multiplier
                            * 0.70
                            * modifiers.direct,
                        haste,
                        yards,
                    )
                })
                .transpose()?,
            storm: if build.is_some_and(|b| b.hero.storm) {
                // Background arcane attack. No Sniper Training, physical armor or Take Aim direct modifier.
                Some(storm::Storm::new(
                    value(storm::DAMAGE, 1, Op::Damage)? * background,
                )?)
            } else {
                None
            },
            volley: build
                .filter(|b| b.volley)
                .map(|b| {
                    volley::Volley::new(
                        haste,
                        value(volley::DAMAGE, 1, Op::Damage)?
                            * multiplier
                            * 0.70
                            * modifiers.direct
                            * modifiers.volley,
                        b.salvo,
                    )
                })
                .transpose()?,
            kill: if build.is_some_and(|b| b.kill) {
                let data = get(KILL)?;
                let Cost::Fixed {
                    amount,
                    resource: "Focus",
                    ..
                } = data.cost
                else {
                    return Err(Error::Unavailable);
                };
                let plain = shot(KILL, 0.70)?;
                let enhanced = Shot {
                    amount: plain.amount * (value(260242, 2, Op::Multiplier)? + hero.kill),
                    rolls_mark: true,
                    ..plain
                };
                Some(KillShot {
                    shots: [plain, enhanced],
                    costs: [amount, amount * value(260242, 3, Op::Multiplier)?],
                    threshold: data
                        .effects
                        .iter()
                        .find(|e| e.index == 2)
                        .ok_or(Error::Unavailable)?
                        .value,
                    cooldown: data
                        .timing
                        .charges
                        .filter(|c| c.count == 1)
                        .ok_or(Error::Unavailable)?
                        .recharge_ms,
                })
            } else {
                None
            },
            explosive: build
                .filter(|b| b.explosive)
                .map(|b| {
                    explosive::Explosive::new(
                        b,
                        stats,
                        haste,
                        yards,
                        multiplier * modifiers.periodic,
                    )
                })
                .transpose()?,
            trueshot,
            batch: false,
            aimed,
            auto,
            swing: (3000. / haste).round() as Ms,
            arcane,
            plain,
            unload_factor,
            steady: shot(STEADY, 0.70 * hero.steady)?,
            cost,
            gain: value(77443, 1, Op::Resource)? + hero.gain,
            max_focus: 100. + hero.focus,
            cast,
            regen: 5. * haste,
        })
    }

    fn residuals(&self, seed: u64, trial: u64) -> Option<finish::Residuals> {
        if self.batch && self.runes.is_none() {
            return None;
        }
        self.finish.as_ref()?.residuals(seed, trial)
    }
    pub fn start(&self, source: Unit) -> Marks<'_> {
        Marks {
            accessories: accessories::State::new(self, 0, 0),
            venom: venom::State::new(self, 0, 0),
            plan: self,
            runes: self.runes.as_ref().map(|_| omnium::State::new(0, 0)),
            bullseye: finish::Bullseye::default(),
            star_delay: None,
            stars: self
                .finish
                .as_ref()
                .and_then(|p| p.stars)
                .map(StackRule::start),
            residuals: self.residuals(0, 0),
            armament_deposits: None,
            deposits: None,
            source,
            focus: self.max_focus,
            updated: 0,
            ready: 0,
            casting: self.aimed.as_ref().map(|_| (0, Cast::Aimed)),
            next_auto: self.aimed.as_ref().map(|_| 100),
            queued: None,
            charge_guard: 0,
            pool: self.aimed.as_ref().map(|a| a.charges.clone()),
            precise_until: 0,
            moon_rng: Stream::new(1253825, 0),
            moon_grants: None,
            mark: mark::Mark::default(),
            rapid_mark: mark::RapidMark::default(),
            second_unload: None,
            pending: Pending::default(),
            spends: 0,
            last_balance: self.max_focus,
            first_auto: true,
            rapid_ready: 0,
            explosive_ready: 0,
            volley_ready: 0,
            ground: None,
            storm: None,
            bounces: None,
            bounce_factor: 1.,
            chakram_until: 0,
            mark_until: 0,
            kill_ready: 0,
            free_until: 0,
            dot: self.explosive.as_ref().map(|x| x.ticks.clone()),
            rapid_react: 0,
            fire_until: 0,
            bullet_until: 0,
            bullet_stacks: 0,
            ts_end: None,
            ts_ready: 0,
            aimed_rate: 1.,
            rapid_rate: 1.,
            channel: None,
            lag: None,
            lock_until: 0,
            quiver_proc: ProcStream::new(0, 0),
            lock_proc: ProcStream::new(0, 0),
            surge_proc: ProcStream::new(0, 0),
        }
    }
}

pub struct Marks<'a> {
    accessories: Option<accessories::State>,
    venom: Option<venom::State<'a>>,
    runes: Option<omnium::State>,
    bullseye: finish::Bullseye,
    stars: Option<TimedStacks>,
    star_delay: Option<Stream>,
    residuals: Option<finish::Residuals>,
    armament_deposits: Option<&'a [(Ms, f64)]>,
    deposits: Option<&'a [(Ms, f64)]>,
    next_auto: Option<Ms>,
    plan: &'a Plan,
    source: Unit,
    focus: f64,
    updated: Ms,
    ready: Ms,
    casting: Option<(Ms, Cast)>,
    queued: Option<Queued>,
    charge_guard: Ms,
    pool: Option<Pool>,
    precise_until: Ms,
    moon_rng: Stream,
    moon_grants: Option<&'a [Ms]>,
    mark: mark::Mark,
    rapid_mark: mark::RapidMark,
    second_unload: Option<Ms>,
    pending: Pending<Shot, 12>,
    spends: usize,
    last_balance: f64,
    first_auto: bool,
    rapid_ready: Ms,
    explosive_ready: Ms,
    volley_ready: Ms,
    ground: Option<PulseTrain>,
    storm: Option<PulseTrain>,
    bounces: Option<PulseTrain>,
    bounce_factor: f64,
    chakram_until: Ms,
    mark_until: Ms,
    kill_ready: Ms,
    free_until: Ms,
    dot: Option<retail_combat::periodic::RefreshedTicks>,
    rapid_react: Ms,
    fire_until: Ms,
    bullet_until: Ms,
    bullet_stacks: u16,
    ts_end: Option<Ms>,
    ts_ready: Ms,
    aimed_rate: f64,
    rapid_rate: f64,
    channel: Option<PulseTrain>,
    lag: Option<Stream>,
    lock_until: Ms,
    surge_proc: ProcStream<'a>,
    quiver_proc: ProcStream<'a>,
    lock_proc: ProcStream<'a>,
}

impl<'a> Marks<'a> {
    fn reset_rapid(&mut self, now: Ms) -> Result<(), Error> {
        // reset(true) requires reaction only if Rapid Fire was on cooldown.
        // Unlike the cooldown this gate cannot be queued or hasted.
        if self.rapid_ready > now {
            let reaction = 100
                + self.surge_proc.rng.delay(250, 50, 0, Ms::MAX)
                + self.surge_proc.rng.exponential(150);
            self.rapid_react = now.checked_add(reaction.min(1400)).ok_or(Error::Duration)?;
            self.rapid_ready = now;
        }
        Ok(())
    }

    /// Diagnostic replay only. Supply one outcome per Rapid Fire channel.
    pub fn replay_quiver(mut self, outcomes: &'a [bool]) -> Self {
        self.quiver_proc.replay(outcomes);
        self
    }
    /// Diagnostic replay only. Supply one outcome per Aimed Shot release.
    pub fn replay_surging(mut self, outcomes: &'a [bool]) -> Self {
        self.surge_proc.replay(outcomes);
        self
    }
    /// Diagnostic replay only. Supply one outcome per auto impact.
    pub fn replay_lock(mut self, outcomes: &'a [bool]) -> Self {
        self.lock_proc.replay(outcomes);
        self
    }

    /// Enable the repeating background action before the first step.
    pub fn with_auto_shot(mut self) -> Self {
        self.next_auto = Some(100);
        self
    }
    /// Default SimC channel latency. Omit only for zero-lag trace controls.
    pub fn with_channel_lag(mut self, seed: u64, trial: u64) -> Self {
        self.accessories = accessories::State::new(self.plan, seed, trial);
        self.venom = venom::State::new(self.plan, seed, trial);
        self.runes = self
            .plan
            .runes
            .as_ref()
            .map(|_| omnium::State::new(seed, trial));
        self.moon_rng = Stream::new(seed ^ 1253825, trial);
        self.quiver_proc.rng = Stream::new(seed ^ 473523, trial);
        self.surge_proc.rng = Stream::new(seed ^ 391559, trial);
        self.lock_proc.rng = Stream::new(seed ^ 194595, trial);
        self.residuals = self.plan.residuals(seed, trial);
        self.lag = Some(Stream::new(seed, trial));
        if self.stars.is_some() {
            self.star_delay = Some(Stream::new(seed ^ 1253750, trial));
        }
        self
    }
    fn channel_tick(&mut self, now: Ms, r: &Rapid) -> Result<(), Error> {
        let after = |ms| now.checked_add(ms).ok_or(Error::Duration);
        let mut tick = self.snapshot(r.tick);
        if let Some(channel) = &mut self.channel {
            if channel.consume(now)? {
                // Snapshot before the last tick expires the buff. Missiles keep it.
                let mut factor = if now < self.fire_until {
                    r.focus_fire.ok_or(Error::Unavailable)?.1
                } else {
                    1.
                };
                if let Some((_, bonus)) = r.mark {
                    factor *= 1. + self.rapid_mark.tick(now) * bonus;
                }
                tick.amount *= factor;
                self.focus = (self.focus + r.gain).min(self.plan.max_focus);
                self.pending.schedule(after(r.tick.travel)?, tick)?;
                self.pool
                    .as_mut()
                    .ok_or(Error::Unavailable)?
                    .reduce((r.reduction as f64 * self.aimed_rate) as Ms)?;
                if channel.next_tick().is_none() {
                    self.fire_until = 0;
                    self.rapid_mark.end();
                    self.channel = None;
                    if self.plan.unload_factor.is_some() {
                        self.second_unload = Some(after(10)?);
                    }
                }
            }
        }
        Ok(())
    }
    /// Trace controls include forced grants and repeated timestamps.
    pub fn replay_marks(mut self, grants: &'a [Ms]) -> Self {
        self.moon_grants = Some(grants);
        self
    }
    pub fn pending_mark_grants(&self) -> usize {
        self.moon_grants.map_or(0, |g| g.len())
    }
    fn roll_mark(&mut self, now: Ms, a: &Aimed) -> Result<(), Error> {
        let chance = if self.ts_end.is_some() {
            (a.mark_chance * (1. + a.frenzy) + a.lunar).min(1.)
        } else {
            a.mark_chance
        };
        self.apply_mark(now, a, chance)
    }
    fn apply_mark(&mut self, now: Ms, a: &Aimed, chance: f64) -> Result<(), Error> {
        // A single success advances Aimed Shot and grants both marks.
        // Keep the exact marginal distributions for builds without feedback.
        let chance = if a.moon_reduction > 0 || self.plan.storm.is_some() {
            if let Some(grants) = self.moon_grants {
                if grants.first() != Some(&now) {
                    if chance == 1. {
                        return Err(Error::Unavailable);
                    }
                    return Ok(());
                }
                self.moon_grants = Some(&grants[1..]);
            } else if chance < 1. && !self.moon_rng.roll(chance) {
                return Ok(());
            }
            self.mark_until = now.checked_add(a.mark_duration).ok_or(Error::Duration)?;
            let pool = self.pool.as_mut().ok_or(Error::Unavailable)?;
            pool.reduce((a.moon_reduction as f64 * self.aimed_rate) as Ms)?;
            if self.queued == Some(Queued::Aimed) && pool.available() > 0 {
                self.ready = now;
            }
            1.
        } else {
            chance
        };
        if let Some(r) = &mut self.runes {
            r.offer(true);
        }
        self.mark.roll(
            now.checked_add(a.mark_duration).ok_or(Error::Duration)?,
            chance,
        );
        if let Some((duration, _)) = self.plan.rapid.as_ref().and_then(|r| r.mark) {
            self.rapid_mark
                .roll(now.checked_add(duration).ok_or(Error::Duration)?, chance);
        }
        Ok(())
    }
    fn grant_lock(&mut self, now: Ms, duration: Ms) -> Result<(), Error> {
        // The native stack-change callback refunds only on a new stack.
        if let Some(r) = &mut self.runes {
            r.offer(false);
        }
        if self.lock_until <= now {
            self.pool.as_mut().ok_or(Error::Unavailable)?.refund(1);
        }
        self.lock_until = now.checked_add(duration).ok_or(Error::Duration)?;
        if self.queued == Some(Queued::Aimed) {
            self.ready = now;
        }
        Ok(())
    }
    pub fn stargazer_stacks(&self) -> u16 {
        self.stars.as_ref().map_or(0, TimedStacks::active)
    }
    fn consume_precise(&mut self, now: Ms) -> Result<(), Error> {
        if now < self.precise_until {
            if let Some(stacks) = &mut self.stars {
                let delay = self
                    .star_delay
                    .as_mut()
                    .map_or(30, |rng| rng.delay(30, 5, 1, Ms::MAX));
                stacks.schedule(now.checked_add(delay).ok_or(Error::Duration)?)?;
            }
            let reduction = self.plan.aimed.as_ref().ok_or(Error::Unavailable)?.focused;
            if reduction > 0 {
                self.pool
                    .as_mut()
                    .ok_or(Error::Unavailable)?
                    .reduce((reduction as f64 * self.aimed_rate) as Ms)?;
            }
        }
        self.precise_until = 0;
        Ok(())
    }
    fn aimed_shot(&mut self, now: Ms, instant: bool) -> Result<Shot, Error> {
        let a = self.plan.aimed.as_ref().ok_or(Error::Unavailable)?;
        self.pool.as_mut().ok_or(Error::Unavailable)?.spend()?;
        self.charge_guard = 1;
        if a.surging > 0. && self.surge_proc.roll(a.surging)? {
            // Surging Shots grants Focus Fire even when Rapid Fire is ready.
            if let Some((duration, _)) = self.plan.rapid.as_ref().and_then(|r| r.focus_fire) {
                self.fire_until = now.checked_add(duration).ok_or(Error::Duration)?;
            }
            self.reset_rapid(now)?;
        }
        if instant {
            self.lock_until = 0;
        } else {
            // A hard cast keeps its start-time duration, but pays the price
            // in effect at release, even if Trueshot has expired.
            self.focus =
                (self.focus - a.preparation[usize::from(self.ts_end.is_some())].cost).max(0.);
        }
        // SimC also records a zero-cost resource event for the instant shot.
        self.spends += 1;
        self.last_balance = self.focus;
        self.precise_until = now.checked_add(a.precise_duration).ok_or(Error::Duration)?;
        let mut shot = self.snapshot(a.shot);
        let mut factor = 1. + self.mark.launch(now) * a.mark_bonus;
        if now < self.bullet_until && self.bullet_stacks > 0 {
            factor *= a.bullet.as_ref().ok_or(Error::Unavailable)?.factor;
            self.bullet_stacks -= 1;
        }
        shot.amount *= factor;
        Ok(shot)
    }

    fn fire_kill(&mut self, now: Ms, k: &KillShot) -> Result<(), Error> {
        let i = usize::from(now < self.precise_until);
        if self.focus < k.costs[i] {
            return Ok(());
        }
        let shot = self.snapshot(k.shots[i]);
        self.consume_precise(now)?;
        self.focus -= k.costs[i];
        self.spends += 1;
        self.last_balance = self.focus;
        self.pending
            .schedule(now.checked_add(shot.travel).ok_or(Error::Duration)?, shot)?;
        self.ready = now.checked_add(shot.gcd).ok_or(Error::Duration)?;
        self.kill_ready = now.checked_add(k.cooldown).ok_or(Error::Duration)?;
        Ok(())
    }
    fn unload(&mut self, now: Ms, second: bool, kill: Option<&KillShot>) -> Result<(), Error> {
        let enhanced = now < self.precise_until;
        let mut shot = if let Some(k) = kill {
            k.shots[usize::from(enhanced)]
        } else if enhanced {
            self.plan.arcane
        } else {
            self.plan.plain
        };
        shot = self.snapshot(shot);
        self.consume_precise(now)?;
        shot.rolls_mark = second && enhanced;
        shot.amount *= self.plan.unload_factor.ok_or(Error::Unavailable)?;
        self.pending
            .schedule(now.checked_add(shot.travel).ok_or(Error::Duration)?, shot)
    }

    pub fn last_spend_balance(&self) -> f64 {
        self.last_balance
    }
    pub fn spends(&self) -> usize {
        self.spends
    }
    pub fn trueshot_ready_at(&self) -> Option<Ms> {
        self.plan.trueshot.as_ref().map(|_| self.ts_ready)
    }
    pub fn focus(&self) -> f64 {
        self.focus
    }
}

impl Actor for Marks<'_> {
    fn step<S: Sink>(
        &mut self,
        now: Ms,
        w: &Window<'_>,
        out: &mut Output<'_, S>,
    ) -> Result<Option<Ms>, Error> {
        let [target] = w.phase.enemies[..] else {
            return Err(Error::Unsupported);
        };
        if w.phase.moving || w.end != w.encounter_end || w.start != 0 {
            return Err(Error::Unsupported);
        }
        let p = self.plan;
        self.focus =
            (self.focus + (now - self.updated) as f64 * p.regen / 1000.).min(self.plan.max_focus);
        if let Some(v) = &mut self.venom {
            v.clock.account(self.updated, now);
            if let Some((_, p)) = &mut v.mastery {
                p.account(self.updated, now);
            }
            if let Some(lining) = &mut v.lining {
                lining.account(self.updated, now);
            }
        }
        if let Some(a) = &mut self.accessories {
            a.account(self.updated, now);
            if self.ready == now && self.queued.is_none() && w.encounter_end - now < 21000 {
                a.activate(now)
            }
        }
        self.updated = now;
        let after = |ms| now.checked_add(ms).ok_or(Error::Duration);
        if let Some(pool) = &mut self.pool {
            pool.advance(now)?;
        }
        if self.venom.as_ref().is_some_and(|v| v.next() == Some(now)) {
            self.switch_venom(now)?;
        }
        let p = self.plan;
        if self.ts_end == Some(now) {
            self.set_trueshot(now, p.trueshot.as_ref().ok_or(Error::Unavailable)?, false)?;
            if self.queued == Some(Queued::Aimed) {
                self.ready = self
                    .pool
                    .as_ref()
                    .and_then(Pool::next_recharge)
                    .unwrap_or(now);
            }
        }
        let ground = self.ground.as_ref().and_then(PulseTrain::next_tick) == Some(now)
            || self.bounces.as_ref().and_then(PulseTrain::next_tick) == Some(now);
        let mut landed = ground;
        let mut launched = ground
            || self.next_auto == Some(now) && self.channel.is_none()
            || self.channel.as_ref().and_then(PulseTrain::next_tick) == Some(now)
            || self.casting.is_some_and(|(t, _)| t == now)
            || self.second_unload == Some(now);
        let mut weapon_attempt = self.venom.is_some()
            && (self.stars.as_ref().and_then(TimedStacks::next_application) == Some(now)
                || ground
                || self.second_unload == Some(now)
                || self
                    .runes
                    .as_ref()
                    .is_some_and(|r| r.clock.next_application() == Some(now)));
        if let Some(stacks) = &mut self.stars {
            stacks.advance(now)?;
        }
        let rune_tick = if let Some(r) = &mut self.runes {
            if self.casting.is_some_and(|(t, _)| t == now)
                || self.channel.as_ref().and_then(PulseTrain::next_tick) == Some(now)
                || self.storm.as_ref().and_then(PulseTrain::next_tick) == Some(now)
            {
                r.offer(true);
            }
            if self
                .residuals
                .as_ref()
                .and_then(finish::Residuals::next_event)
                == Some(now)
            {
                r.periodic();
                weapon_attempt |= self.venom.is_some()
                    && self.residuals.as_ref().is_some_and(|d| d.applies_at(now));
            }
            if self.dot.as_ref().and_then(|d| d.next_tick()) == Some(now) {
                r.periodic();
            }
            r.clock.advance(now)
        } else {
            false
        };
        let before = (
            self.spends,
            self.rapid_ready,
            self.volley_ready,
            self.chakram_until,
        );
        self.settle(now, w.encounter_end, target, out)?;
        if let Some(tick) = self.chakram_hit(now)? {
            self.impact(
                now,
                w,
                tick.buffed,
                Event {
                    source: self.source,
                    target,
                    kind: Kind::Damage,
                    spell: tick.spell,
                    amount: tick.amount,
                },
                out,
            )?;
        }
        if let Some(train) = &mut self.storm {
            if train.consume(now)? {
                let tick = self.snapshot(p.storm.as_ref().ok_or(Error::Unavailable)?.tick);
                self.impact(
                    now,
                    w,
                    tick.buffed,
                    Event {
                        source: self.source,
                        target,
                        kind: Kind::Damage,
                        spell: tick.spell,
                        amount: tick.amount,
                    },
                    out,
                )?;
            }
        }
        if let Some(ground) = &mut self.ground {
            if ground.consume(now)? {
                let mut tick = self.snapshot(p.volley.as_ref().ok_or(Error::Unavailable)?.tick);
                if let Some(u) = p.unnatural {
                    tick.amount *= u.factor(w.linear_boss_percent(now));
                }
                self.impact(
                    now,
                    w,
                    tick.buffed,
                    Event {
                        source: self.source,
                        target,
                        kind: Kind::Damage,
                        spell: tick.spell,
                        amount: tick.amount,
                    },
                    out,
                )?;
            }
        }
        // Resolve an already due tick before refreshing the same target.
        if let Some(dot) = &mut self.dot {
            if let Some(weight) = dot.consume(now)? {
                let tick = self.snapshot(p.explosive.as_ref().ok_or(Error::Unavailable)?.tick);
                self.impact(
                    now,
                    w,
                    tick.buffed,
                    Event {
                        source: self.source,
                        target,
                        kind: Kind::Damage,
                        spell: tick.spell,
                        amount: tick.amount * weight,
                    },
                    out,
                )?;
                if let Some(delta) = p.set_reduction.filter(|&d| d > 0) {
                    self.reduce_on_explosion(now, delta)?;
                }
            }
        }
        while let Some(hit) = self.pending.pop_due(now)? {
            if hit.spell == explosive::ID {
                if let Some(r) = &mut self.runes {
                    r.offer(true);
                }
                self.dot.as_mut().ok_or(Error::Unavailable)?.apply(now)?;
                continue;
            }
            if let Some(a) = &p.aimed {
                landed = true;
                match finish::base(hit.spell) {
                    ARCANE | KILL if hit.rolls_mark => self.roll_mark(now, a)?,
                    AIMED => {
                        if let Some(storm) = &p.storm {
                            if self.mark.consumed() && self.mark_until > now {
                                if self
                                    .storm
                                    .as_ref()
                                    .and_then(PulseTrain::next_tick)
                                    .is_some()
                                {
                                    return Err(Error::Unsupported);
                                }
                                self.storm = Some(storm.start(now)?);
                            }
                        }
                        self.mark.impact();
                    }
                    75 => {
                        if let Some((chance, duration)) = a.lock {
                            if self.lock_proc.roll(chance)? {
                                self.grant_lock(now, duration)?;
                            }
                        }
                    }
                    _ => {}
                }
            }
            self.impact(
                now,
                w,
                hit.buffed,
                Event {
                    source: self.source,
                    target,
                    kind: Kind::Damage,
                    spell: hit.spell,
                    amount: hit.amount,
                },
                out,
            )?;
        }
        if self.next_auto == Some(now) {
            // SimC reschedules interrupted swings. The opening shot keeps
            // retrying at 100 ms until it has actually executed once.
            if self.channel.is_none() {
                self.pending
                    .schedule(after(p.auto.travel)?, self.snapshot(p.auto))?;
                self.first_auto = false;
            }
            self.next_auto = Some(after(if self.first_auto { 100 } else { p.swing })?);
        }
        if let Some((_, kind)) = self.casting.filter(|(t, _)| *t == now) {
            self.casting = None;
            let shot = match kind {
                Cast::Steady => {
                    self.focus = (self.focus + p.gain).min(self.plan.max_focus);
                    if let (Some(pool), Some(a)) = (&mut self.pool, &p.aimed) {
                        pool.reduce((a.reduction as f64 * self.aimed_rate) as Ms)?;
                    }
                    self.snapshot(p.steady)
                }
                Cast::Aimed => self.aimed_shot(now, false)?,
            };
            self.pending.schedule(after(shot.travel)?, shot)?;
        }
        // A queued action is not yet a cast. A charge reset may release it
        // immediately, whereas a proc during a hard cast is saved.
        if self.queued == Some(Queued::Aimed) && self.ready == now {
            self.queued = None;
            let a = p.aimed.as_ref().ok_or(Error::Unavailable)?;
            let prep = a.preparation[usize::from(self.ts_end.is_some())];
            if self.lock_until > now {
                let shot = self.aimed_shot(now, true)?;
                self.pending.schedule(after(shot.travel)?, shot)?;
                self.ready = after(shot.gcd)?;
            } else if self.focus >= prep.cost {
                self.casting = Some((after(prep.cast)?, Cast::Aimed));
                self.ready = after(prep.cast.max(a.shot.gcd))?;
            }
        }
        // The channel's final gain precedes any same-time focus spender.
        if self.channel.is_some() {
            self.channel_tick(now, p.rapid.as_ref().ok_or(Error::Unavailable)?)?;
        }
        // A queued Kill Shot keeps its place even when the last Unload
        // spends Precise Shots during the queue window.
        if self.ready == now && self.queued == Some(Queued::Kill) {
            self.queued = None;
            self.fire_kill(now, p.kill.as_ref().ok_or(Error::Unavailable)?)?;
        }
        if self.ready == now && self.queued.is_none() {
            if let Some(shot) = &p.explosive {
                self.try_explosive(now, shot)?;
            }
        }
        if self.ready == now && matches!(self.queued, None | Some(Queued::Volley)) {
            if let Some(v) = &p.volley {
                self.try_volley(now, v)?;
            }
        }
        // The precombat Aimed Shot is released before the first Trueshot.
        if self.ready == now
            && matches!(self.queued, None | Some(Queued::Trueshot))
            && self.ts_ready.saturating_sub(now) <= 250
        {
            if let Some(t) = p.trueshot.as_ref().filter(|t| {
                self.queued == Some(Queued::Trueshot)
                    || self.use_trueshot(now, w.encounter_end - now, t)
            }) {
                if self.ts_ready > now {
                    self.queued = Some(Queued::Trueshot);
                    self.ready = self.ts_ready;
                } else {
                    self.queued = None;
                    self.set_trueshot(now, t, true)?;
                    launched = true;
                    if let Some(a) = &mut self.accessories {
                        a.activate(now)
                    }
                    if let Some(r) = &mut self.runes {
                        // SimC targets the enemy for the Trueshot cast, before its self aura.
                        r.offer(true);
                    }
                    if let Some(c) = &p.chakram {
                        self.chakram_until = after(c.window)?;
                    }
                    let aimed = p.aimed.as_ref().ok_or(Error::Unavailable)?;
                    if aimed.frenzy > 0. {
                        self.apply_mark(now, aimed, 1.)?;
                    }
                }
            }
        }
        if self.ready == now
            && self.queued.is_none()
            && self.chakram_until > now
            && self.chakram_until - now < 5000
        {
            self.cast_chakram(now)?;
        }
        let kill = p
            .kill
            .as_ref()
            .filter(|k| w.linear_boss_percent(now) <= k.threshold);
        if let Some(r) = &p.rapid {
            if self.second_unload == Some(now) {
                self.second_unload = None;
                self.unload(now, true, kill)?;
            }
            if self.ready == now
                && (now >= self.rapid_react || self.queued == Some(Queued::Rapid))
                && self.rapid_ready.saturating_sub(now) <= 250
            {
                if now < self.rapid_ready {
                    self.queued = Some(Queued::Rapid);
                    self.ready = self.rapid_ready;
                } else {
                    self.queued = None;
                    let build = p.build.ok_or(Error::Unavailable)?;
                    let aimed = p.aimed.as_ref().ok_or(Error::Unavailable)?;
                    // Live bugs=1 rolls at channel start with both talents.
                    if build.no_scope && build.unload {
                        self.roll_mark(now, aimed)?;
                    }
                    if build.unload {
                        self.unload(now, false, kill)?;
                    }
                    if build.no_scope {
                        self.precise_until = after(aimed.precise_duration)?;
                    }
                    if r.quiver > 0. && self.quiver_proc.roll(r.quiver)? {
                        self.grant_lock(now, aimed.lock.ok_or(Error::Unavailable)?.1)?;
                    }
                    if let Some(buff) = &aimed.bullet {
                        self.bullet_until = after(buff.duration)?;
                        self.bullet_stacks = buff.stacks;
                    }
                    self.channel = Some(PulseTrain::new(now, r.interval, r.count)?);
                    self.rapid_ready = after((r.cooldown as f64 * self.rapid_rate) as Ms)?;
                    let duration = r.interval * (r.count - 1) as Ms;
                    let lag = self
                        .lag
                        .as_mut()
                        .map_or(0, |rng| rng.delay(250, 62, 0, Ms::MAX));
                    self.ready = after(duration.max(r.tick.gcd) + lag)?;
                    self.channel_tick(now, r)?;
                }
            }
        }
        if let Some(k) = kill {
            if self.ready == now
                && now < self.precise_until
                && self.focus >= k.costs[1]
                && self.kill_ready.saturating_sub(now) <= 250
            {
                if self.kill_ready > now {
                    self.queued = Some(Queued::Kill);
                    self.ready = self.kill_ready;
                } else {
                    self.fire_kill(now, k)?;
                }
            }
        }
        if self.ready == now {
            if (p.aimed.is_none() || now < self.precise_until) && self.focus >= p.cost {
                let shot = self.snapshot(p.arcane);
                self.consume_precise(now)?;
                self.focus -= p.cost;
                self.spends += 1;
                self.last_balance = self.focus;
                self.pending.schedule(after(p.arcane.travel)?, shot)?;
                self.ready = after(p.arcane.gcd)?;
            } else if now < self.lock_until {
                // A proc gained during an earlier hard cast survives that cast.
                let shot = self.aimed_shot(now, true)?;
                self.pending.schedule(after(shot.travel)?, shot)?;
                self.ready = after(shot.gcd)?;
            } else {
                // cooldown_t::start sets ready one millisecond after an
                // empty pool recharges. A queued cast occupies that delay.
                let queued = match (&p.aimed, &self.pool) {
                    (Some(a), Some(pool)) => {
                        let current = a.preparation[usize::from(self.ts_end.is_some())];
                        let wait = if pool.available() > 0 {
                            0
                        } else {
                            pool.next_recharge().ok_or(Error::Unavailable)? - now
                                + self.charge_guard
                        };
                        (wait <= 250 && self.focus >= current.cost).then_some((
                            Cast::Aimed,
                            current.cast,
                            a.shot.gcd,
                            wait,
                        ))
                    }
                    _ => None,
                };
                let (kind, cast, gcd, wait) =
                    queued.unwrap_or((Cast::Steady, p.cast, p.steady.gcd, 0));
                if queued.is_none() && self.chakram_until > now {
                    self.cast_chakram(now)?;
                } else if wait > 0 {
                    self.queued = Some(Queued::Aimed);
                    self.ready = after(wait)?;
                } else {
                    self.casting = Some((after(cast)?, kind));
                    self.ready = after(cast.max(gcd))?;
                }
            }
        }
        if let Some(r) = &mut self.runes {
            if self.spends != before.0
                || self.rapid_ready > before.1
                || self.volley_ready != before.2
                || before.3 > self.chakram_until
            {
                r.offer(true);
            }
            weapon_attempt |= self.rune_event(rune_tick, now, target, out)?;
        }
        if self.accessories.is_some() {
            launched |= self.spends != before.0
                || self.rapid_ready > before.1
                || self.volley_ready != before.2
                || before.3 > self.chakram_until;
            self.accessory_events(now, w, launched, landed, out)?;
        }
        if let Some(v) = self.venom.as_mut().filter(|_| weapon_attempt) {
            v.attempt(now)?;
            self.switch_venom(now)?;
        }
        Ok([
            self.accessories.as_ref().and_then(accessories::State::next),
            self.venom.as_ref().and_then(venom::State::next),
            self.runes.as_ref().and_then(omnium::State::next_event),
            Some(self.ready),
            self.ts_end,
            self.next_auto,
            self.casting.map(|(t, _)| t),
            self.pending.next_event(),
            self.stars.as_ref().and_then(TimedStacks::next_event),
            self.residuals
                .as_ref()
                .and_then(finish::Residuals::next_event),
            self.armament_deposits
                .and_then(|rows| rows.first().map(|x| x.0)),
            self.deposits.and_then(|rows| rows.first().map(|x| x.0)),
            self.dot.as_ref().and_then(|d| d.next_tick()),
            self.ground.as_ref().and_then(PulseTrain::next_tick),
            self.storm.as_ref().and_then(PulseTrain::next_tick),
            self.bounces.as_ref().and_then(PulseTrain::next_tick),
            self.channel.as_ref().and_then(PulseTrain::next_tick),
            self.second_unload,
        ]
        .into_iter()
        .flatten()
        .min())
    }
}
