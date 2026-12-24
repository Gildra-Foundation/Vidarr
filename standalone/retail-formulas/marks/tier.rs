//! Skulking Viper's Ambush. Count distinct equipped pieces in the shared catalog.
use super::*;

impl Plan {
    /// Apply these set effects once, before grouping candidates. Other item
    /// effects must be resolved separately by the equipment adapter.
    pub fn with_mid2_set(mut self, items: &[u32]) -> Result<Self, Error> {
        let [two, four] = crate::tier::find(254, 2)
            .ok_or(Error::Unavailable)?
            .active(items)
            .map_err(|_| Error::Unavailable)?;
        let Some(two) = two else { return Ok(self) };
        if self.set_reduction.is_some() || !self.build.is_some_and(|b| b.runes) {
            return Err(Error::Unsupported);
        }
        let duration = two
            .effects()
            .find(|e| {
                e.effect.index == 1
                    && e.effect.op == Op::Flat
                    && e.effect.targets.contains(&explosive::ID)
            })
            .ok_or(Error::Unavailable)?
            .raw();
        let factor = |aura: &'static crate::Spell, id, periodic| {
            let target = spell(id).ok_or(Error::Unavailable)?;
            aura.effects()
                .find_map(|e| e.amount_factor(target, periodic))
                .ok_or(Error::Unavailable)
        };
        let damage = factor(two, explosive::ID, true)?;
        let (aimed, rapid, reduction) = if let Some(four) = four {
            let delta = four
                .effects()
                .find(|e| e.effect.index == 2 && e.effect.title.ends_with("Dummy (4)"))
                .ok_or(Error::Unavailable)?
                .raw();
            if delta <= 0. || delta.fract() != 0. {
                return Err(Error::Duration);
            }
            (
                factor(four, AIMED, false)?,
                factor(four, 257045, false)?,
                delta as Ms,
            )
        } else {
            (1., 1., 0)
        };
        if duration <= 0. || duration.fract() != 0. {
            return Err(Error::Duration);
        }
        let apply = |p: &mut Plan| -> Result<(), Error> {
            p.explosive
                .as_mut()
                .ok_or(Error::Unsupported)?
                .extend(duration as Ms, damage)?;
            p.aimed.as_mut().ok_or(Error::Unsupported)?.shot.amount *= aimed;
            p.rapid.as_mut().ok_or(Error::Unsupported)?.tick.amount *= rapid;
            p.set_reduction = Some(reduction);
            Ok(())
        };
        apply(&mut self)?;
        if let Some(v) = &mut self.venom {
            apply(&mut v.active)?;
            if let Some(pair) = &mut v.insight {
                for p in pair.iter_mut() {
                    apply(p)?;
                }
            }
        }
        Ok(self)
    }
}

impl Marks<'_> {
    pub(super) fn reduce_on_explosion(&mut self, now: Ms, reduction: Ms) -> Result<(), Error> {
        let delta = (reduction as f64 * self.rapid_rate) as Ms;
        if self.rapid_ready.saturating_sub(now) <= delta {
            self.reset_rapid(now)?;
        } else {
            self.rapid_ready -= delta;
        }
        let pool = self.pool.as_mut().ok_or(Error::Unavailable)?;
        pool.reduce((reduction as f64 * self.aimed_rate) as Ms)?;
        match self.queued {
            Some(Queued::Aimed) => {
                self.ready = if pool.available() > 0 {
                    now
                } else {
                    pool.next_recharge().ok_or(Error::Unavailable)? + self.charge_guard
                }
            }
            Some(Queued::Rapid) => self.ready = self.rapid_ready.max(now),
            _ => {}
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use retail_combat::{Encounter, Phase};
    fn make(sources: u8, ratings: [f64; 4]) -> Plan {
        let code = include_str!("../tests/marks_dwarf.csv")
            .lines()
            .nth(1)
            .unwrap()
            .split(',')
            .next()
            .unwrap();
        let build = Sentinel::from_simc_profile(&format!(
            "talents={code}\nomnium_talents=136822:1/136819:1/136817:1/136818:1/136814:1"
        ))
        .unwrap();
        Plan::venomcursed_344(
            1801,
            934,
            Ratings::secondary(ratings),
            40.,
            build,
            Race::Dwarf,
            sources,
        )
        .unwrap()
    }
    #[test]
    fn proc_at_charge_completion_preserves_the_queued_action_guard() {
        let fight = Encounter::new(vec![Phase {
            duration: 120000,
            moving: false,
            in_melee: false,
            enemies: vec![1],
        }])
        .unwrap();
        // A 59.789 s proc occurs after a charge returns, 1 ms before
        // the queued Aimed Shot. Do not schedule an already consumed time.
        let p = make(1, [954., 406., 1447., 243.])
            .with_mid2_set(&crate::tier::find(254, 2).unwrap().items)
            .unwrap();
        let mut a = p.start(7).with_channel_lag(322000000, 3228);
        assert!(fight.dps(&mut a).unwrap() > 0.);
        let mut a = p.start(7);
        let pool = a.pool.as_mut().unwrap();
        pool.spend().unwrap();
        pool.advance(59789).unwrap();
        pool.spend().unwrap();
        a.queued = Some(Queued::Aimed);
        a.ready = 59790;
        a.venom.as_mut().unwrap().clock.end = 71789;
        a.switch_venom(59789).unwrap();
        assert_eq!(a.ready, 59790);
    }

    #[test]
    fn both_tier_thresholds_and_shared_driver() {
        let items = crate::tier::find(254, 2).unwrap().items;
        let plan = |n| {
            make(2, [1163., 333., 1447., 107.])
                .with_mid2_set(&items[..n])
                .unwrap()
        };
        let zero = plan(0);
        let two = plan(2);
        let four = plan(4);
        assert!(zero.set_reduction.is_none());
        assert_eq!(two.set_reduction, Some(0));
        assert_eq!(four.set_reduction, Some(500));
        assert_eq!(
            two.explosive.as_ref().unwrap().tick.amount,
            zero.explosive.as_ref().unwrap().tick.amount * 1.05
        );
        assert_eq!(
            two.rapid.as_ref().unwrap().tick.amount,
            zero.rapid.as_ref().unwrap().tick.amount
        );
        assert_eq!(
            four.rapid.as_ref().unwrap().tick.amount,
            two.rapid.as_ref().unwrap().tick.amount * 1.05
        );
        let active = &four.venom.as_ref().unwrap().active;
        assert_eq!(active.set_reduction, Some(500));
        assert_eq!(active.runes.as_ref().unwrap().vers, 1.);
        assert_eq!(
            (crate::MID2.double_up, crate::MID2.double_down),
            (755, -125)
        );
        let mut a = four.start(7);
        a.set_trueshot(0, four.trueshot.as_ref().unwrap(), true)
            .unwrap();
        let pool = a.pool.as_mut().unwrap();
        pool.spend().unwrap();
        let before = pool.next_recharge().unwrap();
        a.rapid_ready = 14100;
        a.reduce_on_explosion(0, 500).unwrap();
        assert_eq!(a.rapid_ready, 14100 - 312);
        assert_eq!(
            a.pool.as_ref().unwrap().next_recharge().unwrap(),
            before - 357
        );
        // An adjustment that completes the cooldown requires a reaction
        // for the next decision. A later tick cannot delay it again.
        a.rapid_ready = 312;
        a.reduce_on_explosion(0, 500).unwrap();
        assert_eq!(a.rapid_ready, 0);
        let reaction = a.rapid_react;
        assert!((100..=1400).contains(&reaction));
        a.reduce_on_explosion(0, 500).unwrap();
        assert_eq!(a.rapid_react, reaction);
        assert!(four.with_mid2_set(&items).is_err());
    }
}
