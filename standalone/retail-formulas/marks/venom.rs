//! Venomcursed Critical Strike on the level-344 Caustic Repose Greatbow.
//! A trial borrows prepared plans. Switching ratings never allocates a plan.
use super::*;
use crate::{enchants::Proc, MID2};
use retail_combat::haste::Change;

pub(super) struct Effect {
    pub active: Plan,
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
    /// one proc clock and one buff, including when both are equipped.
    pub fn venomcursed_344(
        agility: u32,
        weapon_sum: u32,
        ratings: Ratings,
        yards: f64,
        build: Sentinel,
        race: Race,
        sources: u8,
    ) -> Result<Self, Error> {
        let (up, down) = match sources {
            1 => (MID2.leg_up, MID2.leg_down),
            2 => (MID2.double_up, MID2.double_down),
            _ => return Err(Error::Unsupported),
        };
        if !build.runes || build.critical {
            return Err(Error::Unsupported);
        }
        let mut plan = Self::sentinel_bow_for(agility, weapon_sum, ratings, yards, build, race)?;
        let mut raised = ratings;
        raised.crit += f64::from(up);
        raised.haste += f64::from(down);
        raised.mastery += f64::from(down);
        // SimC clamps negative damage versatility after the penalty.
        raised.versatility = (raised.versatility + f64::from(down)).max(0.);
        let active = Self::sentinel_bow_for(agility, weapon_sum, raised, yards, build, race)?;
        let crossing = [Cross::new(&plan, &active)?, Cross::new(&active, &plan)?];
        plan.venom = Some(Box::new(Effect { active, crossing }));
        Ok(plan)
    }
}

pub(super) struct State<'a> {
    base: &'a Plan,
    pub effect: &'a Effect,
    pub clock: Proc,
    pub active: bool,
}
impl<'a> State<'a> {
    pub fn new(base: &'a Plan, seed: u64, trial: u64) -> Option<Self> {
        Some(Self {
            base,
            effect: base.venom.as_deref()?,
            clock: Proc::for_trigger(seed, trial, 1307906),
            active: false,
        })
    }
    pub fn at(&self, active: bool) -> &'a Plan {
        if active {
            &self.effect.active
        } else {
            self.base
        }
    }
    pub fn attempt(&mut self, now: Ms) -> Result<(), Error> {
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
    pub(super) fn switch_venom(&mut self, now: Ms) -> Result<(), Error> {
        let Some(v) = &mut self.venom else {
            return Ok(());
        };
        let active = now < v.clock.end;
        if active == v.active {
            return Ok(());
        }
        let new = v.at(active);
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
