//! Convert total ratings (level 90 by default). Add class baselines and apply
//! class-specific mastery effects after conversion. Values are fractions
//! except for mastery, which is measured in points.
use crate::{
    Error, AVOIDANCE, CRIT, DAMAGE_VERS, HASTE, HEAL_VERS, HUMAN_PERCENT, LEECH, MASTERY,
    MITIGATION, MITIGATION_VERS, SECONDARY, SPEED, TERTIARY,
};

/// Rating needed for one percentage point (one point for mastery).
/// All levels share the same diminishing-return curves in this build.
pub(crate) struct Scale {
    pub crit: f64,
    pub haste: f64,
    pub mastery: f64,
    pub damage_vers: f64,
    pub heal_vers: f64,
    pub mitigation_vers: f64,
    pub leech: f64,
    pub speed: f64,
    pub avoidance: f64,
}

// Live 12.1.0.69587, revision 18428cd. Reproducible with the read-only
// rating_data.snapshot(dbc, 81) on engine/dbc/generated/sc_scale_data.inc,
// __combat_ratings column 81. Use the same item_scaling.inc DR curves.
const LEVEL_81: Scale = Scale {
    crit: 13.58403151,
    haste: 12.99342144,
    mastery: 13.58403151,
    damage_vers: 15.94647177,
    heal_vers: 15.94647177,
    mitigation_vers: 31.89294354,
    leech: 20.37633812,
    speed: 3.396056354,
    avoidance: 10.86738033,
};

const LEVEL_90: Scale = Scale {
    crit: CRIT,
    haste: HASTE,
    mastery: MASTERY,
    damage_vers: DAMAGE_VERS,
    heal_vers: HEAL_VERS,
    mitigation_vers: MITIGATION_VERS,
    leech: LEECH,
    speed: SPEED,
    avoidance: AVOIDANCE,
};

impl Scale {
    pub(crate) fn for_level(level: u8) -> Result<&'static Self, Error> {
        match level {
            81 => Ok(&LEVEL_81),
            90 => Ok(&LEVEL_90),
            _ => Err(Error::Entry),
        }
    }
}

#[derive(Default, Debug, Clone, Copy)]
pub struct Ratings {
    pub crit: f64,
    pub haste: f64,
    pub mastery: f64,
    pub versatility: f64,
    pub leech: f64,
    pub speed: f64,
    pub avoidance: f64,
}
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Bonuses {
    pub crit: f64,
    pub haste: f64,
    pub mastery_points: f64,
    pub damage_versatility: f64,
    pub healing_versatility: f64,
    pub mitigation_versatility: f64,
    pub leech: f64,
    pub speed: f64,
    pub avoidance: f64,
}

fn curve(points: &[(f64, f64)], value: f64) -> f64 {
    if value <= points[0].0 {
        return points[0].1;
    }
    for pair in points.windows(2) {
        let [(x, y), (end, limit)] = [pair[0], pair[1]];
        if value <= end {
            return y + (limit - y) * (value - x) / (end - x);
        }
    }
    points.last().unwrap().1
}

impl Ratings {
    pub fn secondary([crit, haste, mastery, versatility]: [f64; 4]) -> Self {
        Self {
            crit,
            haste,
            mastery,
            versatility,
            ..Self::default()
        }
    }

    /// At level 90, The Human Spirit multiplies only the four secondary ratings.
    pub fn human(self) -> Result<Bonuses, Error> {
        self.human_at(&LEVEL_90)
    }

    pub(crate) fn human_at(self, scale: &Scale) -> Result<Bonuses, Error> {
        self.convert_at([1. + HUMAN_PERCENT / 100.; 4], scale)
    }

    /// Multipliers follow the same order as secondary(). Sum equipment
    /// and temporary ratings before rounding the modified totals once.
    pub fn convert(self, multipliers: [f64; 4]) -> Result<Bonuses, Error> {
        self.convert_at(multipliers, &LEVEL_90)
    }

    pub(crate) fn convert_at(self, multipliers: [f64; 4], scale: &Scale) -> Result<Bonuses, Error> {
        let mut raw = [self.crit, self.haste, self.mastery, self.versatility];
        let valid = |v: f64| v.is_finite() && v >= 0.;
        if !raw
            .into_iter()
            .chain(multipliers)
            .chain([self.leech, self.speed, self.avoidance])
            .all(valid)
        {
            return Err(Error::Stats);
        }
        for (rating, mul) in raw.iter_mut().zip(multipliers) {
            *rating = (*rating * mul).round();
            if !valid(*rating) {
                return Err(Error::Overflow);
            }
        }
        let [crit, haste, mastery, vers] = raw;
        let secondary = |rating: f64, per_point: f64| {
            let fraction = rating / (100. * per_point);
            if fraction * 100. <= SECONDARY[1].0 && SECONDARY[1].0 == SECONDARY[1].1 {
                fraction
            } else {
                curve(SECONDARY, fraction * 100.) / 100.
            }
        };
        let tertiary =
            |rating: f64, per_point: f64| curve(TERTIARY, rating.round() / per_point) / 100.;
        Ok(Bonuses {
            crit: secondary(crit, scale.crit),
            haste: secondary(haste, scale.haste),
            mastery_points: curve(SECONDARY, mastery / scale.mastery),
            damage_versatility: secondary(vers, scale.damage_vers),
            healing_versatility: secondary(vers, scale.heal_vers),
            mitigation_versatility: curve(MITIGATION, vers / scale.mitigation_vers) / 100.,
            leech: tertiary(self.leech, scale.leech),
            speed: tertiary(self.speed, scale.speed),
            avoidance: tertiary(self.avoidance, scale.avoidance),
        })
    }
}

#[test]
fn dr_edges_and_invalid_totals() {
    for points in [SECONDARY, TERTIARY, MITIGATION] {
        for &(x, y) in points {
            assert_eq!(curve(points, x), y);
        }
        assert_eq!(curve(points, 10000.), points.last().unwrap().1);
    }
    let b = Ratings::secondary([1380., 1760., 2300., 3240.])
        .convert([1.; 4])
        .unwrap();
    assert_eq!(
        (
            b.crit,
            b.haste,
            b.mastery_points,
            b.damage_versatility,
            b.mitigation_versatility
        ),
        (0.3, 0.39, 47., 0.54, 0.27)
    );
    for n in [f64::NAN, f64::INFINITY, -1.] {
        assert_eq!(Ratings::secondary([n; 4]).human(), Err(Error::Stats));
        assert_eq!(Ratings::default().convert([n; 4]), Err(Error::Stats));
    }
    assert_eq!(
        Ratings::secondary([f64::MAX; 4]).human(),
        Err(Error::Overflow)
    );
}

/// SimC util::race_id(RACE_MAGHAR_ORC) (the client uses 36).
pub const MAGHAR_ORC: u8 = 14;

/// Live attributes before equipment, buffs or racial passives.
/// Race indices follow SimC util::race_id, not a game client enum.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Attributes {
    pub strength: i32,
    pub agility: i32,
    pub stamina: i32,
    pub intellect: i32,
}

impl Attributes {
    /// Level 90 by default, as for Ratings::convert.
    pub fn base(spec: u16, race_id: u8) -> Result<Self, Error> {
        Self::base_at(spec, race_id, 90)
    }

    pub(crate) fn base_at(spec: u16, race_id: u8, level: u8) -> Result<Self, Error> {
        if race_id == 23 {
            return Err(Error::Entry);
        }
        let class = crate::spec(spec).ok_or(Error::Entry)?.class;
        let base = match (level, class) {
            // M70 engine/dbc/sc_extra_data.inc, __gt_class_stats_by_level,
            // Warrior row 81. __gt_race_stats is shared across levels.
            (81, 1) => &[192, 132, 2801, 130],
            (90, _) => crate::BASE_CLASSES
                .get(class as usize)
                .ok_or(Error::Entry)?,
            _ => return Err(Error::Entry),
        };
        let race = crate::BASE_RACES
            .get(race_id as usize)
            .ok_or(Error::Entry)?;
        let [strength, agility, stamina, intellect] = std::array::from_fn(|i| base[i] + race[i]);
        Ok(Self {
            strength,
            agility,
            stamina,
            intellect,
        })
    }
}
