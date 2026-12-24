//! Venomcursed Critical Strike from level-344 equipment.
//! A trial borrows prepared plans. Switching ratings never allocates a plan.
use super::*;
use crate::{enchants::Proc, MID2};
use retail_combat::haste::Change;

/// Only rings may vary within a group. Tier thresholds are added after
/// construction, so batch::score includes them separately in its key.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub(super) struct RingGroup {
    build: Sentinel,
    race: u8,
    yards: u64,
    agility: u32,
    weapon_sum: u32,
    ratings: [u64; 7],
    sources: (u8, bool),
    mail: bool,
    linings: u8,
    colors: u8,
    weapon_enchant: Option<u32>,
    accessories: Accessories,
}

pub(super) struct Effect {
    pub group: RingGroup,
    pub ring_bonus: f64,
    pub active: Plan,
    // Insight changes AP only. Both variants reuse the same critical
    // transitions and mastery factors for projectiles already in flight.
    pub insight: Option<Box<[Plan; 2]>>,
    // Indexed by the proc state at release when it changes in flight.
    pub crossing: [Cross; 2],
}

pub(super) struct Cross {
    pub crit: [[f64; 3]; 4],
    pub finish: finish::Finish,
}

impl Cross {
    fn new(release: &Plan, impact: &Plan) -> Result<Self, Error> {
        let b = release.build.ok_or(Error::Unsupported)?;
        let modifiers = b.passives.modifiers()?;
        let crit = f64::from_bits(release.runes.as_ref().ok_or(Error::Unsupported)?.crit);
        let mut t = release.trueshot.as_ref().ok_or(Error::Unsupported)?.clone();
        let other = impact.trueshot.as_ref().ok_or(Error::Unsupported)?;
        // Roll the crit at launch. Penetrating Shots reads crit again at impact.
        for (i, (extra, bonus)) in t.crit_state.iter_mut().enumerate() {
            let new = other.crit_state[i].1;
            for k in 0..3 {
                let chance =
                    (crit + *extra + if k == 2 { modifiers.auto_crit } else { 0. }).min(1.);
                let scale = chance * if k == 2 { 1. } else { modifiers.crit_bonus };
                t.crit[i][k] *= (1. + scale * new) / (1. + scale * *bonus);
            }
            *bonus = new;
        }
        Ok(Self {
            crit: t.crit,
            finish: finish::Finish::new(
                b,
                release.unnatural,
                crit,
                modifiers.auto_crit,
                modifiers.crit_bonus,
                &t,
            )?,
        })
    }
}

impl Plan {
    /// Level 344, item 268207 with bonus 13708. Inputs include static bow stats.
    pub fn caustic_repose_344(
        agility: u32,
        weapon_sum: u32,
        ratings: Ratings,
        yards: f64,
        build: Sentinel,
        race: Race,
    ) -> Result<Self, Error> {
        Self::venomcursed_344(agility, weapon_sum, ratings, yards, build, race, 1)
    }
    /// Count distinct level-344 sources with driver 1307906. They share
    /// one proc clock and one buff, including the scaled necklace contribution.
    pub fn venomcursed_344(
        agility: u32,
        weapon_sum: u32,
        ratings: Ratings,
        yards: f64,
        build: Sentinel,
        race: Race,
        sources: impl Into<crate::mid2::VenomSources>,
    ) -> Result<Self, Error> {
        Self::equipped_bow(
            agility,
            weapon_sum,
            ratings,
            yards,
            build,
            race,
            sources.into(),
            ArmorEffects::default(),
        )
    }

    pub fn equipped_bow(
        agility: u32,
        weapon_sum: u32,
        ratings: Ratings,
        yards: f64,
        build: Sentinel,
        race: Race,
        sources: crate::mid2::VenomSources,
        armor: ArmorEffects,
    ) -> Result<Self, Error> {
        if armor.linings_331 > 2 || armor.diamond_colors > 4 {
            return Err(Error::Unsupported);
        }
        let (up, down) = sources.ratings()?;
        if !build.runes || build.critical {
            return Err(Error::Unsupported);
        }
        let prepare =
            |agi, stats| Self::prepare(agi, weapon_sum, stats, yards, Some(build), race, armor);
        let mut plan = prepare(agility, ratings)?;
        let mut raised = ratings;
        raised.crit += f64::from(up);
        raised.haste += f64::from(down);
        raised.mastery += f64::from(down);
        // SimC clamps negative damage versatility after the penalty.
        raised.versatility = (raised.versatility + f64::from(down)).max(0.);
        let active = prepare(agility, raised)?;
        let insight = if armor.linings_331 == 0 {
            None
        } else {
            let agi = agility
                .checked_add(MID2.lining * u32::from(armor.linings_331))
                .ok_or(Error::InvalidAmount)?;
            Some(Box::new([prepare(agi, ratings)?, prepare(agi, raised)?]))
        };
        let crossing = [Cross::new(&plan, &active)?, Cross::new(&active, &plan)?];
        let group = RingGroup {
            build,
            race: race as u8,
            yards: yards.to_bits(),
            agility,
            weapon_sum,
            ratings: [
                ratings.crit,
                ratings.haste,
                ratings.mastery,
                ratings.versatility,
                ratings.leech,
                ratings.speed,
                ratings.avoidance,
            ]
            .map(f64::to_bits),
            sources: (sources.armor_and_weapon, sources.necklace),
            mail: armor.full_mail,
            linings: armor.linings_331,
            colors: armor.diamond_colors,
            weapon_enchant: armor.weapon_enchant,
            accessories: armor.accessories,
        };
        let ring_bonus = crate::critical::CriticalDamage::default()
            .with_rings(armor.rings)
            .map_err(|_| Error::Unsupported)?
            .bonus();
        plan.venom = Some(Box::new(Effect {
            group,
            ring_bonus,
            active,
            crossing,
            insight,
        }));
        Ok(plan)
    }
}

pub(super) struct State<'a> {
    base: &'a Plan,
    pub effect: &'a Effect,
    pub clock: Proc,
    pub lining: Option<Proc>,
    pub mastery: Option<(crate::enchants::RatingProc, Proc)>,
    insight: bool,
    pub active: bool,
}
impl<'a> State<'a> {
    pub fn new(base: &'a Plan, seed: u64, trial: u64) -> Option<Self> {
        Some(Self {
            base,
            effect: base.venom.as_deref()?,
            clock: Proc::for_trigger(seed, trial, 1307906),
            mastery: base
                .runes
                .as_ref()?
                .enchant
                .map(|rule| (rule, Proc::for_trigger(seed, trial, rule.trigger))),
            lining: base
                .venom
                .as_ref()?
                .insight
                .as_ref()
                .map(|_| Proc::for_trigger(seed, trial, 1229511)),
            insight: false,
            active: false,
        })
    }
    pub fn next(&self) -> Option<Ms> {
        let end = self.active.then_some(self.clock.end);
        if self.insight {
            let t = self.lining.as_ref()?.end;
            Some(end.map_or(t, |u| u.min(t)))
        } else {
            end
        }
    }
    pub fn at(&self, active: bool) -> &'a Plan {
        if active {
            &self.effect.active
        } else {
            self.base
        }
    }
    pub fn attempt(&mut self, now: Ms) -> Result<(), Error> {
        if let Some((rule, p)) = &mut self.mastery {
            p.trigger(rule.rate, rule.duration, now)?;
        }
        if let Some(p) = &mut self.lining {
            let (_, _, rate, duration, _) = crate::ARCANOWEAVE;
            p.trigger(rate, duration, now)?;
        }
        let carry = self
            .clock
            .end
            .saturating_sub(now)
            .min(MID2.duration * 3 / 10);
        if self.clock.trigger(MID2.rate, MID2.duration, now)? {
            self.clock.end += carry;
        }
        Ok(())
    }
}
impl Marks<'_> {
    /// Applications and milliseconds active through the supplied encounter end.
    pub fn venom_counts(&self, end: Ms) -> (u32, Ms) {
        self.venom.as_ref().map_or((0, 0), |v| {
            (
                v.clock.starts + v.clock.refreshes,
                v.clock.uptime + end.min(v.clock.end).saturating_sub(self.updated),
            )
        })
    }
    pub fn mastery_counts(&self, end: Ms) -> (u32, Ms) {
        self.venom
            .as_ref()
            .and_then(|v| v.mastery.as_ref())
            .map_or((0, 0), |(_, p)| {
                (
                    p.starts + p.refreshes,
                    p.uptime + end.min(p.end).saturating_sub(self.updated),
                )
            })
    }
    pub fn lining_counts(&self, end: Ms) -> (u32, Ms) {
        self.venom
            .as_ref()
            .and_then(|v| v.lining.as_ref())
            .map_or((0, 0), |p| {
                (
                    p.starts + p.refreshes,
                    p.uptime + end.min(p.end).saturating_sub(self.updated),
                )
            })
    }
    pub(super) fn switch_venom(&mut self, now: Ms) -> Result<(), Error> {
        let Some(v) = &mut self.venom else {
            return Ok(());
        };
        let active = now < v.clock.end;
        let insight = v.lining.as_ref().is_some_and(|p| now < p.end);
        if active == v.active && insight == v.insight {
            return Ok(());
        }
        let new = if insight {
            &v.effect.insight.as_ref().ok_or(Error::Unavailable)?[usize::from(active)]
        } else {
            v.at(active)
        };
        v.insight = insight;
        if active == v.active {
            self.plan = new;
            return Ok(());
        }
        let change = Change::new(1. / self.plan.haste, 1. / new.haste)?;
        if let Some(t) = self.next_auto.filter(|&t| !self.first_auto && t > now) {
            self.next_auto = Some(change.swing(now, t)?.max(now + 1));
        }
        let t = new.trueshot.as_ref().ok_or(Error::Unavailable)?;
        let pool = self.pool.as_mut().ok_or(Error::Unavailable)?;
        // A finished recharge can still have a 1 ms action guard. The
        // following charge being retimed must not consume this guard.
        let waiting_for_charge = pool.available() == 0;
        pool.retime(
            change,
            if self.ts_end.is_some() {
                t.fast_interval
            } else {
                t.normal_interval
            },
        )?;
        self.charge_guard = 0;
        if waiting_for_charge && self.queued == Some(Queued::Aimed) {
            self.ready = if pool.available() > 0 {
                now
            } else {
                pool.next_recharge().ok_or(Error::Unavailable)?
            };
        }
        v.active = active;
        self.plan = new;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use retail_combat::{trials::estimate, Encounter, Phase};
    fn build() -> Sentinel {
        let code = include_str!("../tests/marks_dwarf.csv")
            .lines()
            .nth(1)
            .unwrap()
            .split(',')
            .next()
            .unwrap();
        Sentinel::from_simc_profile(&format!(
            "talents={code}\nomnium_talents=136822:1/136819:1/136817:1/136818:1/136814:1"
        ))
        .unwrap()
    }
    fn plan(proc: bool) -> Plan {
        let make = if proc {
            Plan::caustic_repose_344
        } else {
            Plan::sentinel_bow_for
        };
        make(
            1801,
            934,
            Ratings::secondary([1163., 333., 1447., 107.]),
            40.,
            build(),
            Race::Dwarf,
        )
        .unwrap()
    }
    #[test]
    fn insight_overlaps_venom_without_touching_swing_timing() {
        let base = Plan::equipped_bow(
            1718,
            934,
            Ratings::secondary([1083., 349., 1484., 123.]),
            40.,
            build(),
            Race::Dwarf,
            crate::mid2::VenomSources {
                armor_and_weapon: 2,
                necklace: true,
            },
            ArmorEffects {
                full_mail: true,
                rings: [Some(7967); 2],
                diamond_colors: 4,
                weapon_enchant: None,
                accessories: Accessories::None,
                linings_331: 2,
            },
        )
        .unwrap()
        .with_mid2_set(&crate::tier::find(254, 2).unwrap().items)
        .unwrap();
        let mut a = base.start(7);
        let damage = a.plan.auto.amount;
        a.first_auto = false;
        a.next_auto = Some(3000);
        a.venom.as_mut().unwrap().clock.end = 12333;
        a.switch_venom(333).unwrap();
        let swing = a.next_auto;
        let venom = a.plan.auto.amount;
        a.venom.as_mut().unwrap().lining.as_mut().unwrap().end = 22333;
        a.switch_venom(2333).unwrap();
        assert_eq!(swing, a.next_auto);
        assert!(a.plan.auto.amount > venom);
        assert_eq!(a.plan.set_reduction, Some(500));
        assert_eq!(a.venom.as_ref().unwrap().next(), Some(12333));
        a.switch_venom(12333).unwrap();
        assert_eq!(a.venom.as_ref().unwrap().next(), Some(22333));
        assert!(a.plan.auto.amount > damage);
        a.switch_venom(22333).unwrap();
        assert_eq!(a.plan.auto.amount, damage);
        assert_eq!(a.venom.as_ref().unwrap().next(), None);
    }
    #[test]
    fn haste_changes_swing_and_recharge_without_moving_an_active_cast() {
        // SimC 1.690s activation at 365 haste. 1126 ms remain on auto.
        let base = Plan::caustic_repose_344(
            207,
            934,
            Ratings::secondary([1248., 365., 1484., 123.]),
            40.,
            build(),
            Race::Dwarf,
        )
        .unwrap();
        let mut a = base.start(7);
        a.first_auto = false;
        a.next_auto = Some(2816);
        a.casting = Some((2600, Cast::Steady));
        let pool = a.pool.as_mut().unwrap();
        pool.spend().unwrap();
        pool.advance(1690).unwrap();
        let before = pool.next_recharge().unwrap();
        a.venom.as_mut().unwrap().clock.end = 13690;
        a.switch_venom(1690).unwrap();
        assert_eq!(a.next_auto, Some(2829));
        assert_eq!(a.casting.unwrap().0, 2600);
        assert!(a.pool.as_ref().unwrap().next_recharge().unwrap() > before);
        assert!((1. / a.plan.haste - 0.9172284691039929).abs() < 1e-12);
    }
    #[test]
    fn ring_interpolation_preserves_each_trial_distribution_and_tier_boundary() {
        let fight = Encounter::new(vec![Phase {
            duration: 120000,
            moving: false,
            in_melee: false,
            enemies: vec![1],
        }])
        .unwrap();
        let make = |rings, count, linings| {
            Plan::equipped_bow(
                1718,
                934,
                Ratings::secondary([1083., 349., 1484., 123.]),
                40.,
                build(),
                Race::Dwarf,
                crate::mid2::VenomSources {
                    armor_and_weapon: 2,
                    necklace: true,
                },
                ArmorEffects {
                    full_mail: true,
                    rings,
                    diamond_colors: 4,
                    weapon_enchant: None,
                    accessories: Accessories::None,
                    linings_331: linings,
                },
            )
            .unwrap()
            .with_mid2_set(&crate::tier::find(254, 2).unwrap().items[..count])
            .unwrap()
        };
        let high = Some(7967);
        let low = Some(7966);
        let plans = vec![
            make([low, high], 5, 2),
            make([high; 2], 2, 2),
            make([high; 2], 5, 2),
            make([None; 2], 5, 2),
            make([high, None], 5, 2),
            make([low; 2], 5, 2),
            make([low, None], 5, 2),
            make([high; 2], 5, 0),
        ];
        let direct: Vec<_> = plans
            .iter()
            .map(|plan| {
                estimate(100, |trial| {
                    fight.dps(&mut plan.start(7).with_channel_lag(938, trial))
                })
                .unwrap()
            })
            .collect();
        let shared = batch::score(&fight, plans, 4.try_into().unwrap(), 100, 938).unwrap();
        assert_eq!(direct.len(), shared.len());
        for (x, y) in direct.into_iter().zip(shared) {
            assert_eq!(x.count, y.count);
            assert!((x.mean / y.mean - 1.).abs() < 1e-10);
            assert!((x.se / y.se - 1.).abs() < 1e-10);
        }
    }

    #[test]
    fn same_static_ratings_do_not_merge_proc_and_plain_timelines() {
        let fight = Encounter::new(vec![Phase {
            duration: 120000,
            moving: false,
            in_melee: false,
            enemies: vec![1],
        }])
        .unwrap();
        let expected = [true, false].map(|proc| {
            let p = plan(proc);
            estimate(48, |trial| {
                fight.dps(&mut p.start(7).with_channel_lag(42, trial))
            })
            .unwrap()
        });
        assert_ne!(expected[0], expected[1]);
        for workers in [1, 4] {
            let actual = batch::score(
                &fight,
                vec![plan(false), plan(true)],
                workers.try_into().unwrap(),
                48,
                42,
            )
            .unwrap();
            assert_eq!(actual, [expected[1], expected[0]]);
        }
    }
}
