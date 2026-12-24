//! Hunter class effects for the fixed, stationary Sentinel encounter.
use super::*;

#[derive(Default, Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub(super) struct Class {
    precision: bool,
    serrated: u8,
    arsenal: bool,
    trigger: u8,
    keen: u8,
    combat: bool,
    unnatural: bool,
}

#[derive(Clone, Copy)]
pub(super) struct Unnatural {
    bonus: f64,
    threshold: f64,
}
impl Unnatural {
    pub fn factor(self, health: f64) -> f64 {
        // sc_hunter.cpp: both composite_target_da_multiplier and
        // residual_bleed_base_t::base_ta apply this literal on Live.
        self.bonus * if health < self.threshold { 1.0476 } else { 1. }
    }
}
pub(super) struct Factors {
    pub agility: f64,
    pub haste: f64,
    pub crit: f64,
    pub rating: f64,
    pub auto: f64,
    pub aimed: f64,
    pub unnatural: Option<Unnatural>,
}
impl Class {
    pub fn take(entries: &mut Vec<(u32, u8)>) -> Self {
        let mut class = Self::default();
        entries.retain(|&(id, rank)| {
            match (id, rank) {
                (126443, 1) => class.precision = true,
                (126447, 1 | 2) => class.serrated = rank,
                (126450, 1) => class.unnatural = true,
                (126453, 1) => class.arsenal = true,
                (126460, 1 | 2) => class.trigger = rank,
                (126473, 1 | 2) => class.keen = rank,
                (136677, 1) => class.combat = true,
                // MID2 utility, defenses and movement. No incoming damage,
                // interrupts, displacement or utility casts in this model.
                (
                    126444 | 126454 | 126457 | 126459 | 126466 | 126468 | 126470 | 126475 | 126484
                    | 126489 | 126490 | 128413 | 135705 | 135708 | 135709 | 135711 | 136670
                    | 136685,
                    1,
                )
                | (126465 | 126481 | 135710, 1 | 2) => {}
                _ => return true,
            }
            false
        });
        class
    }
    pub fn factors(self) -> Result<Factors, Error> {
        let mut f = Factors {
            agility: 1.,
            haste: 1.,
            crit: 0.,
            rating: 1.,
            auto: 1.,
            aimed: 1.,
            unnatural: None,
        };
        for (entry, rank) in [
            (126443, self.precision as u8),
            (126447, self.serrated),
            (126450, self.unnatural as u8),
            (126453, self.arsenal as u8),
            (126460, self.trigger),
            (126473, self.keen),
            (136677, self.combat as u8),
        ] {
            if rank == 0 {
                continue;
            }
            let selected = crate::select(254, &[(entry, rank)]).map_err(|_| Error::Unavailable)?;
            let effect = |idx| {
                selected[0]
                    .effects()
                    .find(|e| e.effect.index == idx)
                    .ok_or(Error::Unavailable)
            };
            let e = effect(1)?;
            let direct = |id| {
                e.amount_factor(spell(id).ok_or(Error::Unavailable)?, false)
                    .ok_or(Error::Unavailable)
            };
            match entry {
                // Marksmanship masks effect 2 (melee auto attacks).
                126443 => f.auto = direct(75)?,
                126447 if e.effect.id == 1166362 => f.rating = 1. + e.raw() / 100.,
                126450 => {
                    if !spell(459529)
                        .ok_or(Error::Unavailable)?
                        .effects()
                        .any(|a| a.effect.index == 1 && a.effect.targets.contains(&volley::DAMAGE))
                    {
                        return Err(Error::Unavailable);
                    }
                    f.unnatural = Some(Unnatural {
                        bonus: 1. + e.raw() / 100.,
                        threshold: effect(3)?.raw(),
                    });
                }
                126453 => f.aimed = direct(AIMED)?,
                126460 if e.effect.op == Op::Multiplier => f.haste = 1. + e.raw() / 100.,
                126473 if e.effect.op == Op::CritChance => f.crit = e.raw() / 100.,
                136677 if e.effect.op == Op::Multiplier => f.agility = 1. + e.raw() / 100.,
                _ => return Err(Error::Unavailable),
            }
        }
        Ok(f)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn class_ranks_and_target_modifiers() {
        for rank in [1, 2] {
            let f = Class::take(&mut vec![
                (126443, 1),
                (126447, rank),
                (126450, 1),
                (126453, 1),
                (126460, rank),
                (126473, rank),
                (136677, 1),
            ])
            .factors()
            .unwrap();
            assert_eq!(f.agility, 1.03);
            assert_eq!(f.haste, 1. + 0.01 * f64::from(rank));
            assert_eq!(f.rating, 1. + 0.02 * f64::from(rank));
            assert_eq!(f.crit, 0.02 * f64::from(rank));
            assert_eq!(f.auto, 1.25);
            assert_eq!(f.aimed, 1.10);
            let u = f.unnatural.unwrap();
            assert_eq!(u.factor(20.), 1.10);
            assert_eq!(u.factor(19.999), 1.10 * 1.0476);
        }
    }

    #[test]
    fn keep_unknown_entries_and_bad_ranks_for_the_coverage_report() {
        let mut entries = vec![(126460, 3), (126443, 2), (135710, 3), (117555, 1)];
        let before = entries.clone();
        assert_eq!(Class::take(&mut entries), Class::default());
        assert_eq!(entries, before);
    }
}
