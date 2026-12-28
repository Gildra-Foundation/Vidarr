//! Shared Thunder Clap / Blast progress and two independent wall clocks.
//! Buff deadlines use thirds of a microsecond. Only recharge is hasted.
use super::{Error, Failure, Phases, Point, SlayerTiming};
use crate::fury::{cooldowns::Cooldown, Fury};

const MS: u64 = 3000;

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Default)]
pub(super) struct Time {
    pub avatar_cd: u64,
    pub clap: u64,
    pub blast_left: u32,
}

#[derive(Default)]
pub(super) struct Rules {
    pub manual: Option<Cooldown>,
    pub extension: u32,
    duration: u32,
    cap: u8,
    surge: bool,
}

fn thirds(ms: u64) -> Result<u32, Error> {
    u32::try_from(ms.checked_mul(MS).ok_or(Error::Overflow)?).map_err(|_| Error::Overflow)
}

impl Rules {
    pub fn new(build: &Fury, phases: &Phases) -> Result<Self, Failure> {
        if !phases.up.avatar && phases.up.clap.is_none() {
            return Ok(Self::default());
        }
        let manual = build
            .entry(112285)
            .map(|_| build.variable_avatar())
            .transpose()?;
        let extension = if phases.up.avatar {
            thirds(build.capacitance_ms()?)?
        } else {
            0
        };
        let down = phases.snapshot(false, false);
        let mut rules = Self {
            manual,
            extension,
            ..Default::default()
        };
        if let Some(b) = down.blast.as_ref() {
            rules.duration = thirds(b[0].duration_ms)?;
            rules.cap = b[0].max_stacks;
        }
        if let Some(c) = down.clap.as_ref() {
            let up = phases.up.clap.as_ref().ok_or(Error::Entry)?[0].base_cooldown_ms;
            rules.surge = c[0].base_cooldown_ms != up;
            if (rules.surge && c[0].base_cooldown_ms != 2 * up)
                || (rules.cap == 0
                    && (manual.is_some_and(|a| a.storm_charges > 0)
                        || phases.cast().is_some_and(|r| r.snap_induction)))
            {
                return Err(Error::Entry.into());
            }
        }
        Ok(rules)
    }

    pub fn grant(&self, x: &mut Point, count: u8) {
        // With no Clap, no stack can be spent or alter the priority.
        if self.cap > 0 && count > 0 {
            x.s.blast.count = x.s.blast.count.saturating_add(count).min(self.cap);
            x.thunder.blast_left = self.duration;
        }
    }

    pub fn spend(&self, x: &mut Point) -> Result<(), Error> {
        x.s.blast.spend()?;
        if x.s.blast.count == 0 {
            x.thunder.blast_left = 0;
        }
        if x.s.storm.0 > 0 {
            x.s.storm.0 =
                x.s.storm
                    .0
                    .checked_add(self.extension)
                    .ok_or(Error::Overflow)?;
        }
        Ok(())
    }

    // Only the first transition to Avatar changes the rate. Extension
    // of an already active aura preserves every bit of cooldown progress.
    pub fn extend(&self, x: &mut Point, duration: u32, timing: SlayerTiming) -> Result<(), Error> {
        if duration == 0 {
            return Err(Error::Entry);
        }
        if self.surge && x.s.storm.0 == 0 {
            let left = x.thunder.clap;
            x.thunder.clap = if timing.whole_ms {
                left / (2 * MS) * MS
            } else {
                left.div_ceil(2)
            };
        }
        x.s.storm.0 = x.s.storm.0.checked_add(duration).ok_or(Error::Overflow)?;
        Ok(())
    }

    pub fn activate(
        &self,
        x: &mut Point,
        cast: Cooldown,
        timing: SlayerTiming,
    ) -> Result<(), Error> {
        self.extend(x, thirds(cast.duration_ms)?, timing)?;
        x.thunder.avatar_cd = cast.cooldown_ms * MS;
        if cast.storm_charges > 0 {
            self.grant(x, cast.storm_charges);
            x.thunder.clap = 0;
        }
        Ok(())
    }

    pub fn advance(&self, x: &mut Point, dt: u64) {
        let t = &mut x.thunder;
        t.avatar_cd = t.avatar_cd.saturating_sub(dt);
        t.clap = t.clap.saturating_sub(dt);
        if t.blast_left > 0 {
            t.blast_left = t.blast_left.saturating_sub(dt as u32);
            if t.blast_left == 0 {
                x.s.blast = Default::default();
            }
        }
        // The interval is split at Avatar expiry. All work up to and
        // including that boundary has already been deducted at the fast rate.
        if x.s.storm.0 > 0 {
            x.s.storm.0 -= dt as u32;
            if self.surge && x.s.storm.0 == 0 {
                t.clap *= 2;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::super::Speed;
    use super::*;

    fn rules() -> Rules {
        Rules {
            manual: None,
            surge: true,
            cap: 2,
            duration: 45_000_000,
            extension: 6_000_000,
        }
    }

    #[test]
    fn recharge_tracks_surge_and_haste_but_the_charges_are_not_hasted() {
        let t = rules();
        let mut x = Point::default();
        x.thunder.clap = 5001 * MS;
        t.grant(&mut x, 1);
        t.extend(&mut x, thirds(500).unwrap(), SlayerTiming::M70)
            .unwrap();
        assert_eq!(x.thunder.clap, 2500 * MS);
        t.advance(&mut x, 300 * MS);
        let speed = |h| Speed {
            attack_haste: h,
            swing_time: h,
            swing_damage: 1.,
        };
        SlayerTiming::M70
            .rescale(&mut x, speed(1.), speed(0.75), 8000)
            .unwrap();
        assert_eq!(x.thunder.clap, 1650 * MS);
        t.advance(&mut x, 200 * MS);
        assert_eq!(x.thunder.clap, 2900 * MS);
        assert_eq!(x.thunder.blast_left, thirds(14500).unwrap());
        t.advance(&mut x, 14500 * MS);
        assert_eq!(x.s.blast.count, 0);
    }

    #[test]
    fn grants_refresh_the_shared_timer_and_only_active_avatar_can_extend() {
        let t = rules();
        let mut x = Point::default();
        t.grant(&mut x, 2);
        t.advance(&mut x, 14999 * MS);
        t.grant(&mut x, 1);
        assert_eq!(x.s.blast.count, 2);
        assert_eq!(x.thunder.blast_left, t.duration);
        t.spend(&mut x).unwrap();
        assert_eq!(x.s.storm.0, 0);
        assert_eq!(x.thunder.blast_left, t.duration);
        x.s.storm.0 = 1;
        t.spend(&mut x).unwrap();
        assert_eq!(x.s.storm.0, 1 + t.extension);
        assert_eq!((x.s.blast.count, x.thunder.blast_left), (0, 0));
    }
}

#[cfg(test)]
mod joint;
