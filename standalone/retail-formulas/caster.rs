//! Static first-cast model. No talents, consumables, target auras or subsequent
//! proc state. These controls are deliberately outside the full DPS router.
use crate::{
    critical::CriticalDamage, ratings::Attributes, roster, spell, stock::Gear, Error, Op, Stats,
    Value,
};
use retail_combat::Ms;

#[derive(Clone, Copy, Debug)]
pub struct Snapshot {
    pub intellect: u32,
    pub power: f64,
    pub cast_speed: f64,
    pub crit: f64,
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
        let (spec, id, race, cloth, base_crit, aura, indices): (u16, u32, u8, f64, _, u32, &[u16]) =
            match profile {
                "MID2_Mage_Fire" | "MID2_Mage_Fire_Frostfire" => (
                    63,
                    133,
                    3,
                    crate::CLOTH_63,
                    CriticalDamage::mountain(),
                    137019,
                    &[1],
                ),
                "MID2_Priest_Shadow" | "MID2_Priest_Shadow_Archon" => (
                    258,
                    8092,
                    29,
                    crate::CLOTH_258,
                    CriticalDamage::default(),
                    137033,
                    &[1, 12, 13],
                ),
                _ => return Err(Error::Spec),
            };
        let blueprint = roster::get(spec)?;
        if !blueprint.anchors.contains(&id) || !(1..=40).contains(&yards) {
            return Err(Error::Entry);
        }
        let mut gear = blueprint.gear(profile)?;
        if replace_neck {
            let neck = crate::STOCK_ALTERNATIVES
                .iter()
                .find(|x| x.spec == spec && x.id == 249337)
                .ok_or(Error::Entry)?;
            gear = gear.replaced(neck)?;
        }
        let stats = Snapshot::new(&gear, spec, race, cloth, base_crit)?;
        let mut multiplier = 1.;
        for &idx in indices {
            multiplier *= passive(aura, idx, id, Op::Multiplier)?;
        }
        let ability = spell(id).ok_or(Error::Entry)?;
        let damage = ability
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
            (133, None) => (0, 0.),
            _ => return Err(Error::Entry),
        };
        let flight = match (id, ability.yards_per_second) {
            // sc_mage.cpp fireball_t caps ordinary Fireball travel (no Frostfire Bolt).
            (133, Some(v)) if v > 0. => ((f64::from(yards) * 1000. / v) as Ms).min(750),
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
