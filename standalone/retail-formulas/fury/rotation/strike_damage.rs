//! Reuse one stationary solution across damage-only talent choices.
//! For every affected source we require the *same* damage ratio in
//! every local state, including both sides of an Enrage boundary and
//! each Whirlwind hit. A changed hit rate, proc, cost, cooldown or
//! non-uniform ratio must not be evaluated through this API.
use super::{
    Branch, CriticalDamage, Error, Failure, Fury, ItemStats, Resolution, RotationRates, Target,
    ThunderState, Weapon, WhirlwindState,
};

#[derive(Clone, Copy, Default)]
pub struct StrikeBonuses {
    pub barbaric_training: bool,
    pub crushing_force: bool,
}

pub struct StrikeDamage {
    base: RotationRates,
    bt: f64,
    rb: f64,
    ww: f64,
    clap: f64,
    blast: f64,
}

fn factor<const N: usize>(pairs: [(f64, f64); N]) -> Result<f64, Error> {
    let mut scale: Option<f64> = None;
    for (before, after) in pairs {
        if before == 0. && after == 0. {
            continue;
        }
        let q = after / before;
        if !(before > 0. && q.is_finite() && q > 0.)
            || scale.is_some_and(|s| (q - s).abs() > 1e-12 * s)
        {
            return Err(Error::Entry);
        }
        scale = Some(q);
    }
    Ok(scale.unwrap_or(1.))
}

impl Fury {
    /// Neither 112209 nor 134226 may be preselected. All other talents,
    /// target and equipment are immutable. Temporary crit windows need
    /// separate conditional rewards and stay on the ordinary solver.
    pub fn strike_damage(
        &self,
        branch: Branch,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        weapons: [&Weapon; 2],
        target: impl Into<Target>,
        resolution: impl Into<Resolution>,
    ) -> Result<StrikeDamage, Failure> {
        for entry in [112209, 134226, 112281, 112285, 117402] {
            if self.entry(entry).is_some() {
                return Err(Failure::UnsupportedTalent(entry));
            }
        }
        let mut selected: Vec<_> = self
            .0
            .iter()
            .map(|t| (t.talent().entry, t.rank()))
            .collect();
        selected.extend([(112209, 1), (134226, 1)]);
        // The two active masks are disjoint. Crushing Force #3 only
        // changes BT. Barbaric Training #3-6 modify RB, WW and thunder.
        let enhanced = Self::at_level(&selected, self.level())?;
        let stats = self.precombat(race, items, full_plate)?;
        let dps = weapons.map(|w| w.dps);
        let crit = if race == "dwarf" {
            CriticalDamage::mountain()
        } else {
            CriticalDamage::default()
        };
        let a = self.strike_terms(race, &stats, dps)?;
        let mut b = enhanced.strike_terms(race, &stats, dps)?;
        let bt = factor(std::array::from_fn::<_, 2, _>(|i| {
            (a.bt_hit[i], b.bt_hit[i])
        }))?;
        let rb = factor(std::array::from_fn::<_, 2, _>(|i| {
            (a.rb_mean[i], b.rb_mean[i])
        }))?;
        b.bt_hit = a.bt_hit;
        b.rb_mean = a.rb_mean;
        if a != b {
            return Err(Error::Entry.into());
        }
        let mut ww = [(0., 0.); 12];
        let mut clap = [(0., 0.); 2];
        let mut blast = [(0., 0.); 2];
        for i in 0..2 {
            let enraged = i == 1;
            let cast = |f: &Fury| {
                f.whirlwind(
                    &stats,
                    dps,
                    crit,
                    WhirlwindState {
                        enraged,
                        ..Default::default()
                    },
                )
            };
            let a = cast(self)?;
            let mut b = cast(&enhanced)?;
            for j in 0..6 {
                ww[6 * i + j] = (a.damage[j], b.damage[j]);
            }
            b.damage = a.damage;
            if a != b {
                return Err(Error::Entry.into());
            }

            let state = ThunderState {
                enraged,
                ..Default::default()
            };
            if self.entry(112205).is_some() {
                let a = self.thunder_clap(&stats, dps, crit, state)?;
                let mut b = enhanced.thunder_clap(&stats, dps, crit, state)?;
                clap[i] = (a.damage, b.damage);
                b.damage = a.damage;
                if a != b {
                    return Err(Error::Entry.into());
                }
            }
            if self.entry(117382).is_some() {
                let a = self.thunder_blast(&stats, dps, crit, state)?;
                let mut b = enhanced.thunder_blast(&stats, dps, crit, state)?;
                blast[i] = (a.damage, b.damage);
                b.damage = a.damage;
                if a != b {
                    return Err(Error::Entry.into());
                }
            }
        }
        let (ww, clap, blast) = (factor(ww)?, factor(clap)?, factor(blast)?);
        let base = self.rotation(branch, race, items, full_plate, weapons, target, resolution)?;
        Ok(StrikeDamage {
            base,
            bt,
            rb,
            ww,
            clap,
            blast,
        })
    }
}

impl StrikeDamage {
    pub fn rates(&self, bonuses: StrikeBonuses) -> Result<RotationRates, Failure> {
        let mut rates = self.base.clone();
        if bonuses.barbaric_training {
            rates.raging_blow_dps *= self.rb;
            rates.whirlwind_dps *= self.ww;
            rates.clap_dps *= self.clap;
            rates.blast_dps *= self.blast;
        }
        if bonuses.crushing_force {
            rates.bloodthirst_dps *= self.bt;
        }
        rates.dps = rates.total_damage()?;
        Ok(rates)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn inconsistent_local_rewards_are_rejected() {
        assert_eq!(factor([(0., 0.), (2., 3.), (4., 6.)]), Ok(1.5));
        for other in [
            (0., 1.),
            (3., 4.),
            (1., f64::INFINITY),
            (1., 0.),
            (-1., -1.),
        ] {
            assert_eq!(factor([(2., 3.), other]), Err(Error::Entry));
        }
    }
}
