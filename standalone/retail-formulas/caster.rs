//! First casts on gear and repeated direct casts with static ratings.
//! No chosen talents, proc timeline or full DPS routing.
use crate::{
    critical::CriticalDamage, ratings::Attributes, roster, spell, stock::Gear, Error, Op, Stats,
    Value,
};
use retail_combat::Ms;
use std::collections::VecDeque;

#[derive(Clone, Copy, Debug)]
pub struct Snapshot {
    pub intellect: u32,
    pub power: f64,
    pub cast_speed: f64,
    pub crit: f64,
    pub mastery_points: f64,
    pub versatility: f64,
    critical: CriticalDamage,
}

#[derive(Clone, Copy, Debug)]
pub struct Direct {
    pub stats: Snapshot,
    pub spell: u32,
    pub cast: Ms,
    pub gcd: Ms,
    pub flight: Ms,
    pub cooldown: Ms,
    pub insanity: f64,
    pub hit: f64,
}

fn critical(gear: &Gear, base: CriticalDamage) -> Result<CriticalDamage, Error> {
    let mut rings = [None; 2];
    let mut colors = 0u8;
    let mut diamond = false;
    for item in gear.items() {
        for field in item.encoded.split(',') {
            if let Some(s) = field.strip_prefix("gem_id=") {
                for id in s.split('/') {
                    match id {
                        "240892" | "240894" => colors |= 1,
                        "240900" | "240902" => colors |= 2,
                        "240906" => colors |= 4,
                        "240916" | "240918" => colors |= 8,
                        "240967" => diamond = true,
                        "240983" => (),
                        _ => return Err(Error::Entry),
                    }
                }
            }
            if let (10..=11, Some(s)) = (item.slot, field.strip_prefix("enchant_id=")) {
                rings[item.slot - 10] = Some(s.parse().map_err(|_| Error::Entry)?);
            }
        }
    }
    base.with_rings(rings)?.with_diamond(if diamond {
        colors.count_ones() as u8
    } else {
        0
    })
}

impl Snapshot {
    fn new(
        gear: &Gear,
        spec: u16,
        race: u8,
        cloth: f64,
        base_crit: CriticalDamage,
    ) -> Result<Self, Error> {
        let base = Attributes::base(spec, race)?;
        if gear
            .items()
            .any(|i| matches!(i.slot, 0 | 2 | 4..=9) && (i.class, i.subclass) != (4, 1))
        {
            return Err(Error::Entry);
        }
        let intellect = (f64::from(base.intellect + gear.totals()[3]) * cloth).floor() as u32;
        let stats = gear.ratings().convert([1.; 4])?;
        Ok(Self {
            intellect,
            power: f64::from(intellect) + f64::from(gear.totals()[21]),
            cast_speed: 1. / (1. + stats.haste),
            crit: (0.05 + stats.crit).min(1.),
            mastery_points: 8. + stats.mastery_points,
            versatility: stats.damage_versatility,
            critical: critical(gear, base_crit)?,
        })
    }
}

fn passive(aura: u32, index: u16, target: u32, op: Op) -> Result<f64, Error> {
    let e = spell(aura)
        .ok_or(Error::Entry)?
        .effects()
        .find(|e| e.effect.index == index && e.effect.targets.contains(&target))
        .ok_or(Error::Entry)?;
    match e.evaluate(Stats::default())? {
        Value::Number(kind, value) if kind == op => Ok(value),
        _ => Err(Error::Entry),
    }
}

impl Direct {
    /// Resolve a naked talent tree on an archived gear set, optionally with
    /// the verified H16 necklace replacement. Only the opening hit is modeled.
    pub fn opening(profile: &str, replace_neck: bool, yards: u32) -> Result<Self, Error> {
        let (spec, race, cloth, base_crit) = match profile {
            "MID2_Mage_Fire" | "MID2_Mage_Fire_Frostfire" => {
                (63, 3, crate::CLOTH_63, CriticalDamage::mountain())
            }
            "MID2_Priest_Shadow" | "MID2_Priest_Shadow_Archon" => {
                (258, 29, crate::CLOTH_258, CriticalDamage::default())
            }
            _ => return Err(Error::Spec),
        };
        let blueprint = roster::get(spec)?;
        let mut gear = blueprint.gear(profile)?;
        if replace_neck {
            let neck = crate::STOCK_ALTERNATIVES
                .iter()
                .find(|x| x.spec == spec && x.id == 249337)
                .ok_or(Error::Entry)?;
            gear = gear.replaced(neck)?;
        }
        let stats = Snapshot::new(&gear, spec, race, cloth, base_crit)?;
        Self::prepare(spec, stats, yards)
    }

    fn prepare(spec: u16, stats: Snapshot, yards: u32) -> Result<Self, Error> {
        let (id, aura, indices): (u32, u32, &[u16]) = match spec {
            63 => (133, 137019, &[1]),
            64 => (116, 137020, &[1]),
            258 => (8092, 137033, &[1, 12, 13]),
            265 => (686, 137043, &[6]),
            266 => (686, 137044, &[1, 5]),
            _ => return Err(Error::Spec),
        };
        if !roster::get(spec)?.anchors.contains(&id) || !(1..=40).contains(&yards) {
            return Err(Error::Entry);
        }
        let ability = spell(id).ok_or(Error::Entry)?;
        // Frostbolt schedules a linked impact. Its damage modifiers belong
        // to the child spell, while cast and travel still belong to the parent.
        let impact = if id == 116 {
            let first = ability
                .effects()
                .find(|e| e.effect.index == 1)
                .ok_or(Error::Entry)?;
            match first.evaluate(Stats::default())? {
                Value::Link(Op::Trigger, 228597) => 228597,
                _ => return Err(Error::Entry),
            }
        } else {
            id
        };
        let mut multiplier = 1.;
        for &idx in indices {
            multiplier *= passive(aura, idx, impact, Op::Multiplier)?;
        }
        if spec == 64 {
            let mastery = spell(1246752)
                .ok_or(Error::Entry)?
                .effects()
                .find(|e| e.effect.index == 1 && e.effect.targets.contains(&impact))
                .ok_or(Error::Entry)?;
            let Value::Number(Op::Mastery, bonus) = mastery.evaluate(Stats {
                mastery_points: stats.mastery_points,
                ..Stats::default()
            })?
            else {
                return Err(Error::Entry);
            };
            multiplier *= 1. + bonus;
        }
        let damage = spell(impact)
            .ok_or(Error::Entry)?
            .effects()
            .find(|e| e.effect.index == 1)
            .ok_or(Error::Entry)?;
        let Value::Number(Op::Damage, amount) = damage.evaluate(Stats {
            spell_power: stats.power,
            ..Stats::default()
        })?
        else {
            return Err(Error::Entry);
        };
        let timing = ability.timing;
        let (cooldown, insanity) = match (id, timing.charges) {
            (8092, Some(pool)) if pool.count == 1 => {
                let gain = ability
                    .effects()
                    .find(|e| {
                        e.effect.index == 2
                            && e.effect.op == Op::Resource
                            && e.effect.resource == "insanity"
                    })
                    .ok_or(Error::Entry)?;
                (
                    (pool.recharge_ms as f64 * stats.cast_speed) as Ms,
                    (gain.raw() + passive(aura, 6, id, Op::Flat)?) / gain.effect.divisor,
                )
            }
            (116 | 133 | 686, None) => (0, 0.),
            _ => return Err(Error::Entry),
        };
        let flight = match (id, ability.yards_per_second) {
            // sc_mage.cpp fireball_t caps ordinary Fireball travel (no Frostfire Bolt).
            (133, Some(v)) if v > 0. => ((f64::from(yards) * 1000. / v) as Ms).min(750),
            (116 | 686, Some(v)) if v > 0. => (f64::from(yards) * 1000. / v) as Ms,
            (8092, None) => 0,
            _ => return Err(Error::Entry),
        };
        Ok(Self {
            stats,
            spell: id,
            cast: (timing.cast_ms.ok_or(Error::Entry)? as f64 * stats.cast_speed).round() as Ms,
            gcd: ((timing.gcd_ms.ok_or(Error::Entry)? as f64 * stats.cast_speed) as Ms).max(750),
            flight,
            cooldown,
            insanity,
            hit: amount * multiplier * (1. + stats.versatility),
        })
    }
    pub fn damage(self, crit: bool) -> f64 {
        if crit {
            self.hit * (1. + self.stats.critical.bonus())
        } else {
            self.hit
        }
    }
    pub fn expected(self) -> f64 {
        self.hit * self.stats.critical.expected(self.stats.crit)
    }
}

use retail_combat::{Actor, Error as CombatError, Event, Kind, Output, Sink, Unit, Window};

/// Direct-only, fixed-rating dwarf controls. No linked spells or resource spenders.
pub struct Series {
    cast: Direct,
    source: Unit,
    ready: Ms,
    casting: Option<(Ms, Unit)>,
    missiles: VecDeque<(Ms, Unit)>,
    executes: u32,
}

impl Series {
    /// Level 90, no equipment effects, armor bonus or chosen talents.
    /// Ratings and bonus intellect are raw inputs before conversion.
    pub fn dwarf(
        spec: u16,
        bonus_intellect: u32,
        ratings: crate::ratings::Ratings,
        yards: u32,
        source: Unit,
    ) -> Result<Self, Error> {
        let intellect = (Attributes::base(spec, 3)?.intellect as u32)
            .checked_add(bonus_intellect)
            .ok_or(Error::Overflow)?;
        let stats = ratings.convert([1.; 4])?;
        let cast = Direct::prepare(
            spec,
            Snapshot {
                intellect,
                power: intellect.into(),
                cast_speed: 1. / (1. + stats.haste),
                crit: (0.05 + stats.crit).min(1.),
                mastery_points: 8. + stats.mastery_points,
                versatility: stats.damage_versatility,
                critical: CriticalDamage::mountain(),
            },
            yards,
        )?;
        Ok(Self {
            cast,
            source,
            ready: 0,
            casting: None,
            missiles: VecDeque::new(),
            executes: 0,
        })
    }

    pub fn cast(&self) -> Direct {
        self.cast
    }
    pub fn executes(&self) -> u32 {
        self.executes
    }
    /// Exact time integral for uninterrupted casts and a persistent target.
    /// The encounter is half-open. A shot arriving exactly at the end misses.
    pub fn stationary_damage(&self, duration: Ms) -> f64 {
        let first = self.cast.cast + self.cast.flight;
        let period = self.cast.gcd.max(self.cast.cast + self.cast.cooldown);
        if duration <= first {
            0.
        } else {
            (1 + (duration - first - 1) / period) as f64 * self.cast.expected()
        }
    }
}

impl Actor for Series {
    fn step<S: Sink>(
        &mut self,
        now: Ms,
        w: &Window<'_>,
        out: &mut Output<'_, S>,
    ) -> Result<Option<Ms>, CombatError> {
        let target = match w.phase.enemies.as_slice() {
            [] => None,
            [t] => Some(*t),
            _ => return Err(CombatError::Unsupported),
        };
        let after = |ms| now.checked_add(ms).ok_or(CombatError::Duration);
        if let Some((end, t)) = self.casting {
            if w.phase.moving || target != Some(t) {
                self.casting = None;
            } else if end == now {
                self.casting = None;
                self.ready = self.ready.max(after(self.cast.cooldown)?);
                self.executes = self.executes.checked_add(1).ok_or(CombatError::Duration)?;
                // Flight time is constant for this series, so arrival order is FIFO.
                self.missiles.push_back((after(self.cast.flight)?, t));
            }
        }
        if let Some(&(impact, t)) = self.missiles.front() {
            if target != Some(t) {
                self.missiles.clear();
            } else if now == impact {
                self.missiles.pop_front();
                out.emit(Event {
                    source: self.source,
                    target: t,
                    spell: self.cast.spell,
                    kind: Kind::Damage,
                    amount: self.cast.expected(),
                })?;
            }
        }
        let mut wake = self.missiles.front().map(|x| x.0);
        if let Some(t) = target.filter(|_| !w.phase.moving) {
            if self.casting.is_none() && self.ready <= now {
                self.casting = Some((after(self.cast.cast)?, t));
                self.ready = after(self.cast.gcd)?;
            }
            let next = self.casting.map_or(self.ready, |x| x.0);
            wake = Some(wake.map_or(next, |u| u.min(next)));
        }
        Ok(wake)
    }
}
