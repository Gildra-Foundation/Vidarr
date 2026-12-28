//! Finite single-target Slayer. The physical action is selected once, before
//! the shared PRD outcome. Immediate damage integrates both outcomes. Only
//! the successor needs to know which branch produced the new stacks.
mod bleeds;
pub(super) mod dynamic;
pub(super) mod spin;
use super::{
    super::{reuse, storm, Branch},
    executioner::Tracker,
    Action, Candidate, Error, Failure, Reward, Storm,
};
use crate::fury::bloodbath::Bleed;
use crate::{
    critical::CriticalDamage,
    fury::{
        dominance::{Dominance, DominanceOutcome, DominanceState},
        executioner::StackTerms,
    },
};

pub(super) fn phase(c: Candidate<'_>, variable: bool) -> Result<Storm, Failure> {
    let b = c.build;
    // The outer single-target APL selects this list only with Dominance.
    b.entry(117411).ok_or(Error::Entry)?;
    let reck = b.entry(112281).is_some();
    let modes = b.rotation_modes(Branch::Slayer);
    // Keep the stationary guard intact. This path has its own cooldown,
    // pandemic, rolling bleed and executioner clocks.
    let supported = |id| match id {
        112281 | 136451 | 136735 | 112271 | 137472 | 112284 | 117383 | 117407 | 117417 | 112198
        | 118850 | 117406 | 123770 | 136074 => true,
        112224 | 112267 | 112275 | 136076 | 136449 | 123409 | 117384 | 112274 => variable,
        // M70 apl_warrior.cpp:39–79. This list never casts Avatar or
        // Thunder Clap. No Thane trigger is admitted by the Slayer guard.
        112205 | 112285 => variable,
        // Without Sudden Death neither the guaranteed grant nor the
        // Bladestorm extension is available (sc_warrior.cpp:3281,4350).
        117385 => variable && b.entry(112301).is_none(),
        134032 => reck,
        137002..=137004 => reck && b.berserker_rank().is_ok(),
        _ => false,
    };
    if let Some(id) = b.rotation_blockers(modes).find(|&id| !supported(id)) {
        return Err(Failure::UnsupportedTalent(id));
    }
    let prepare = b.model_factory_timed(
        Branch::Slayer,
        c.race,
        c.items,
        c.full_plate,
        c.weapons,
        c.target,
        c.resolution,
        None,
        variable,
    )?;
    let plain = prepare(false, false, 0)?;
    let timed = if reck {
        Some((prepare(true, false, 0)?, b.recklessness_cooldown()?))
    } else {
        None
    };
    let phases = storm::Phases::slayer(plain, timed)?;
    let stacks = (b.berserker_rank()? > 0)
        .then(|| {
            if variable {
                storm::berserk::Table::with_minimum(&phases, &prepare, 750_000)
            } else {
                storm::berserk::Table::new(&phases, &prepare)
            }
        })
        .transpose()?;
    Ok(Storm {
        key: reuse::Key::new(
            b,
            c.race,
            c.items,
            c.full_plate,
            c.weapons,
            c.target,
            c.resolution,
            false,
        )?
        .slayer(),
        period: phases.period().unwrap_or(64 * 3),
        phases,
        stacks,
        manual: 0,
        charges: 0,
    })
}

struct Terms {
    strike: [Dominance; 2],
    blade: Option<spin::Cast>,
    reap: Option<[crate::fury::reap::Reap; 2]>,
    execute: StackTerms,
    rend: Option<Bleed>,
    gushing: Option<Bleed>,
}

/// A direct-only bonus. Deadlines are checked at each eligible contact.
/// No independent draw or extra split of the interval is needed.
#[derive(Clone, Copy, Default)]
pub(super) struct DirectBuff {
    pub thirds: u32,
    pub extra: f64,
}

impl DirectBuff {
    fn load(selected: bool, aura: u32, hits: &[u32]) -> Result<Self, Error> {
        if !selected {
            return Ok(Self::default());
        }
        let spell = crate::spell(aura).ok_or(Error::Entry)?;
        let Some(crate::Lifetime::Finite(ms)) = spell.timing.duration else {
            return Err(Error::Entry);
        };
        let thirds = u32::try_from(ms.checked_mul(3000).ok_or(Error::Overflow)?)
            .map_err(|_| Error::Overflow)?;
        let extra = crate::shared_modifier(hits, |hit| {
            spell.effects().find_map(|e| e.amount_factor(hit, false))
        })? - 1.;
        if thirds == 0
            || !extra.is_finite()
            || extra <= 0.
            || spell.proc_percent.unwrap_or(0) < 100
            || spell.timing.internal_ms.unwrap_or(0) != 0
        {
            return Err(Error::Entry);
        }
        Ok(Self { thirds, extra })
    }
}

pub(super) struct Slayer {
    levels: Vec<Terms>,
    duration_us: u64,
    rampage_us: u64,
    unit: u64,
    demise: bool,
    rules: spin::Rules,
    pub unhinged: bool,
    pub cyclone: f64,
    pub brutal: DirectBuff,
    pub fierce: DirectBuff,
    pub craze: DirectBuff,
    pub craze_cap: u8,
}

#[derive(Clone, Copy, Default)]
pub(super) struct Split {
    pub action: Option<Action>,
    pub degrees: u64,
    pub proc: bool,
    pub chance: f64,
    pub offset: u64,
    pub grants_on_hit: bool,
    pub delay: Option<u64>,
    pub next: Tracker,
}

impl Slayer {
    pub fn rend(&self) -> bool {
        self.levels[0].rend.is_some()
    }

    pub fn new(c: &Candidate<'_>, phase: &Storm, variable: bool) -> Result<Self, Failure> {
        let b = c.build;
        let dps = c.weapons.map(|w| w.dps);
        let crit = if c.race == "dwarf" {
            CriticalDamage::mountain()
        } else {
            CriticalDamage::default()
        };
        let mut levels = Vec::new();
        // One table per attainable strength and Recklessness state.
        // Health affects the priority, never these two damage terms.
        let limit = phase.stacks.as_ref().map_or(0, |t| t.clock.levels());
        for k in 0..=limit {
            let (stats, _) = b.precombat_with_berserk(c.race, c.items, c.full_plate, k)?;
            for recklessness in [false, true] {
                if recklessness && phase.phases.cast().is_none() {
                    break;
                }
                let make = |enraged| {
                    b.dominance(
                        &stats,
                        dps,
                        crit,
                        DominanceState {
                            enraged,
                            recklessness,
                            ..Default::default()
                        },
                    )
                };
                let reap = if [117406, 117385, 112301]
                    .into_iter()
                    .all(|id| b.entry(id).is_some())
                {
                    let hit = |enraged| b.reap(&stats, dps, crit, enraged, recklessness);
                    Some([hit(false)?, hit(true)?])
                } else {
                    None
                };
                levels.push(Terms {
                    reap,
                    strike: [make(false)?, make(true)?],
                    blade: spin::Cast::prepare(c, &stats, crit, recklessness)?,
                    execute: b.stack_terms_active(&stats, dps, crit, recklessness)?,
                    rend: b
                        .entry(137472)
                        .map(|_| {
                            crate::fury::rotation::rend::active_terms(
                                b,
                                c.race,
                                &stats,
                                dps,
                                recklessness,
                                false,
                            )
                        })
                        .transpose()?,
                    gushing: b
                        .entry(112271)
                        .map(|_| {
                            b.cold_steel(c.race, &stats, dps, recklessness, false)
                                .map(|t| t.bleed)
                        })
                        .transpose()?,
                });
            }
        }
        let model = &phase.phases.up;
        let unit = model.strikes.gcd_us;
        // Only a consuming Execute can trigger Reap against one target.
        // Successive Executes are at least one GCD apart, even on a reset.
        if levels[0]
            .reap
            .is_some_and(|r| r[0].icd_ms * 1000 > if variable { 750_000 } else { unit })
        {
            return Err(Error::Entry.into());
        }
        let law = levels[0].strike[0];
        let rampage_us = law.rampage_delay_ms * 1000;
        let duration_us = b.executioner_duration_ms()? * 1000;
        if (levels[0].rend.is_some()
            && (model.ww_delay[0] != 0 || !model.whirlwind[0].applies_rend))
            || rampage_us != model.rampage_delay[3]
            // The fixed table has no pending hand or explicit ICD at
            // an arbitrary offset. Variable Slayer validates its own layout.
            || (!variable && (model.ww_delay.iter().chain(&model.rampage_delay).any(|&us|us>=unit)
            || law.icd_ms * 1000 > unit
            || 3 * (duration_us + rampage_us) > 67 * unit))
        {
            return Err(Error::Entry.into());
        }
        let unhinged = b.entry(136074).is_some() && levels[0].blade.is_some();
        if unhinged && b.raw(136074, 2) != 100. {
            return Err(Error::Entry.into());
        }
        let (ms, craze_cap, extra) = b.bloodcraze_rules()?.unwrap_or_default();
        let thirds = u32::try_from(ms.checked_mul(3000).ok_or(Error::Overflow)?)
            .map_err(|_| Error::Overflow)?;
        Ok(Self {
            craze: DirectBuff { thirds, extra },
            craze_cap,
            unhinged,
            cyclone: b.cyclone(),
            fierce: DirectBuff::load(b.entry(117384).is_some(), 458689, &[23881, 335096])?,
            brutal: DirectBuff::load(
                b.entry(123409).is_some(),
                446918,
                &crate::fury::rampage::HITS,
            )?,
            rules: spin::Rules::prepare(c, levels[0].blade.as_ref(), unit)?,
            levels,
            duration_us,
            rampage_us,
            unit,
            demise: b.entry(117385).is_some(),
        })
    }

    pub fn split(&self, tracker: Tracker, action: Action) -> Result<[Split; 2], Failure> {
        // A late Rampage or Unhinged hit can still block this group.
        // Compare the ceiling in ms to its integral impact delay. Any
        // incoming lockout has expired by the end of a full GCD.
        let [miss, hit] = self.levels[0].strike[0].outcomes(
            tracker.failures,
            tracker.icd_ms.into(),
            action,
            self.unit / 1000,
        )?;
        let delayed = action == Action::Rampage;
        let advance = |o: DominanceOutcome| {
            tracker.advance(
                o,
                delayed,
                self.unit,
                self.rampage_us,
                self.duration_us,
                self.demise,
            )
        };
        let (no, _) = advance(miss)?;
        let (yes, grant) = advance(hit)?;
        let common = Split {
            action: Some(action),
            degrees: 3,
            proc: false,
            chance: hit.probability,
            offset: if delayed { 3 * self.rampage_us } else { 0 },
            grants_on_hit: grant,
            next: no,
            delay: None,
        };
        Ok([
            common,
            Split {
                next: yes,
                proc: hit.proc,
                delay: grant.then_some(self.rampage_us),
                ..common
            },
        ])
    }

    pub fn reap(&self, level: u8, reck: bool, enraged: bool) -> f64 {
        self.levels[2 * usize::from(level) + usize::from(reck)]
            .reap
            .map_or(0., |pair| pair[usize::from(enraged)].damage)
    }

    pub fn reward(
        &self,
        result: &mut Reward,
        split: Split,
        before: Tracker,
        enraged: bool,
        reck_left: u64,
        physical: f64,
        level: u8,
    ) {
        let active = usize::from(reck_left > split.offset);
        let terms = &self.levels[2 * usize::from(level) + active];
        let up = enraged || split.action == Some(Action::Rampage);
        result.slayer_hits = split.chance;
        result.demise_grants = f64::from(split.grants_on_hit) * split.chance;
        result.slayer = split.chance * terms.strike[usize::from(up)].damage * physical;
        // Base Execute already includes both hands at zero stacks. Only
        // the difference is due here. The off hand sees an immediate proc.
        if split.action == Some(Action::Execute) {
            result.executioner = terms
                .execute
                .expected_bonus(up, before.count(), split.chance)
                * physical;
        }
    }
}

#[cfg(test)]
mod tests;
