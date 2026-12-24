//! Numeric modifiers that cannot change Sentinel's action schedule.
use super::*;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord)]
pub(super) struct Passives {
    obsidian: bool,
    eagle: bool,
    avian: bool,
    unmatched: u8,
    pub aim_rank: u8,
    pub small: u8,
}

#[derive(Default)]
pub(super) struct Modifiers {
    pub auto_crit: f64,
    pub auto_damage: f64,
    pub aimed: f64,
    pub rapid: f64,
    pub precise: f64,
    pub mark: f64,
    pub rapid_mark: f64,
    pub crit_bonus: f64,
    pub direct: f64,
    pub periodic: f64,
    pub volley: f64,
}

impl Passives {
    pub fn take(entries: &mut Vec<(u32, u8)>) -> Self {
        let mut selected = Self::default();
        entries.retain(|&(id, rank)| {
            match (id, rank) {
                (128400, 1 | 2) => selected.small = rank,
                (128380, 1) => selected.obsidian = true,
                (137506, 1) => selected.eagle = true,
                (128710, 1) => selected.avian = true,
                (137057, 1 | 2) => selected.aim_rank = rank,
                (128370, 1 | 2) => selected.unmatched = rank,
                _ => return true,
            }
            false
        });
        selected
    }
    pub fn modifiers(self) -> Result<Modifiers, Error> {
        let mut result = Modifiers {
            auto_damage: 1.,
            crit_bonus: 1.,
            direct: 1.,
            periodic: 1.,
            volley: 1.,
            aimed: 1.,
            rapid: 1.,
            ..Default::default()
        };
        for (entry, rank) in [
            (128380, self.obsidian as u8),
            (137506, self.eagle as u8),
            (128710, self.avian as u8),
            (128370, self.unmatched),
            (137057, self.aim_rank),
            (128400, self.small),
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
            let direct = |idx, id| {
                effect(idx)?
                    .amount_factor(spell(id).ok_or(Error::Unavailable)?, false)
                    .ok_or(Error::Unavailable)
            };
            let add = |id| {
                let e = effect(1)?;
                if e.effect.op != Op::Flat || !e.effect.targets.contains(&id) {
                    return Err(Error::Unavailable);
                }
                Ok(e.raw() / 100.)
            };
            match entry {
                128380 => {
                    result.auto_crit = effect(1)?
                        .critical_chance_delta(75)
                        .ok_or(Error::Unavailable)?;
                    result.auto_damage = direct(2, 75)?;
                }
                137506 => {
                    result.aimed = direct(1, AIMED)?;
                    result.rapid = direct(2, 257045)?;
                }
                128710 => {
                    result.mark = add(1253601)?;
                    result.rapid_mark = add(1301098)?;
                }
                137057 => {
                    let bonus = effect(1)?;
                    result.crit_bonus = bonus
                        .critical_bonus_factor(AIMED)
                        .ok_or(Error::Unavailable)?;
                    result.direct = direct(2, ARCANE)?;
                    result.periodic = effect(3)?
                        .amount_factor(spell(explosive::ID).ok_or(Error::Unavailable)?, true)
                        .ok_or(Error::Unavailable)?;
                    if bonus.critical_bonus_factor(explosive::ID) != Some(result.crit_bonus) {
                        return Err(Error::Unavailable);
                    }
                    for id in [ARCANE, STEADY, 257045, super::KILL, volley::DAMAGE] {
                        if bonus.critical_bonus_factor(id) != Some(result.crit_bonus)
                            || direct(2, id)? != result.direct
                        {
                            return Err(Error::Unavailable);
                        }
                    }
                    if bonus.critical_bonus_factor(75).is_some()
                        || effect(2)?
                            .effect
                            .targets
                            .iter()
                            .any(|id| [75, AIMED].contains(id))
                    {
                        return Err(Error::Unsupported);
                    }
                }
                128400 => {
                    result.periodic *= effect(1)?
                        .amount_factor(spell(explosive::ID).ok_or(Error::Unavailable)?, true)
                        .ok_or(Error::Unavailable)?;
                    result.volley = direct(2, volley::DAMAGE)?;
                }
                128370 => result.precise = add(260242)?,
                _ => return Err(Error::Unsupported),
            }
        }
        Ok(result)
    }
}

#[test]
fn live_rank_overrides_and_targets() {
    for rank in 0..=2 {
        let mut entries = vec![(128380, 1), (137506, 1), (128710, 1), (128404, 1)];
        if rank > 0 {
            entries.push((128370, rank));
        }
        let result = Passives::take(&mut entries).modifiers().unwrap();
        assert_eq!(entries, [(128404, 1)]);
        assert_eq!(result.auto_crit, 0.15);
        assert_eq!(result.auto_damage, 1.25);
        assert_eq!(result.aimed, 1.05);
        assert_eq!(result.rapid, 1.10);
        assert_eq!(result.precise, f64::from(rank) / 10.);
        assert_eq!(result.mark, 0.20);
    }
    let mut invalid = vec![(128370, 3), (128380, 2)];
    assert_eq!(Passives::take(&mut invalid), Passives::default());
    assert_eq!(invalid.len(), 2);
}

#[test]
fn take_aim_uses_both_ranks_and_separate_damage_targets() {
    for (rank, critical, direct) in [(1, 1.05, 1.03), (2, 1.10, 1.06)] {
        let factors = Passives::take(&mut vec![(137057, rank), (128710, 1)])
            .modifiers()
            .unwrap();
        assert_eq!(
            (factors.crit_bonus, factors.direct, factors.rapid_mark),
            (critical, direct, 0.2)
        );
    }
}
