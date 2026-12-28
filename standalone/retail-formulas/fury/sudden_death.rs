//! Fury Sudden Death in Live 18428cd, without set bonuses. Imminent Demise
//! is a separate, conditional grant on a qualifying Slayer's Strike.
//! A row is conditional on the actual foreground action at a decision.
//! Failed and blocked attempts differ even when neither grants a stack.
use super::{equipped::Precombat, priority::Action, Fury};
use crate::{spell, Error, Lifetime, Ms};

// sim/proc_rng.hpp:88–89. Only a capped gap contributes to the BLP sum.
const GAP: u16 = 3_500;
const BLP: u32 = 1_000_000;

/// State immediately before the action. Default is the reset at time zero
/// (sim/proc_rng.cpp:94–106), so the first action at exactly zero is blocked.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct SuddenDeathState {
    pub stacks: u8,
    /// One shared lifetime, even at two stacks.
    pub remaining_ms: u16,
    pub icd_ms: u16,
    /// Time since the last accepted attempt, saturated at 3.5 s.
    pub since_attempt_ms: u16,
    /// Accumulated capped gaps through the last failure, saturated at 1000 s.
    pub blp_ms: u32,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct SuddenDeathOutcome {
    pub probability: f64,
    pub attempt: bool,
    /// A success resets Execute's cooldown, even at the stack cap.
    pub proc: bool,
    /// Execute spends a stack after its own potential proc.
    pub consumed: bool,
    pub next: SuddenDeathState,
}

#[derive(Clone, Copy, Debug)]
pub struct SuddenDeath {
    pub rppm: f64,
    pub icd_ms: u16,
    pub duration_ms: u16,
    pub max_stacks: u8,
}

impl Fury {
    /// In the current unbuffed Fury model attack haste is at least as
    /// fast as spell haste. Use the two-factor form for other conditions.
    pub fn sudden_death(&self, stats: &Precombat) -> Result<SuddenDeath, Error> {
        self.sudden_death_with_haste(stats.attack_haste, stats.attack_haste)
    }

    /// Both haste inputs are time multipliers. Keep the same state if haste
    /// changes. Only the coefficient at the current attempt enters the law.
    pub fn sudden_death_with_haste(
        &self,
        attack_haste: f64,
        spell_haste: f64,
    ) -> Result<SuddenDeath, Error> {
        if self.entry(117385).is_some() && self.entry(117411).is_none() {
            // sc_warrior.cpp:2427–2434 requires Slayer's Dominance.
            return Err(Error::Entry);
        }
        let talent = self.entry(112301).ok_or(Error::Entry)?;
        let passive = spell(talent.talent().spell).ok_or(Error::Entry)?;
        let rate = passive.real_ppm.ok_or(Error::Entry)?;
        if !rate.haste || rate.modifiers != "/w Warrior Fury Set 4pc (id=393709): 4.25" {
            return Err(Error::Entry);
        }
        // sim/proc_rng.cpp:39–65 and player/player_stat_cache.cpp:277–288.
        // The extra set modifier is absent without its aura.
        let rppm = rate.base / attack_haste.min(spell_haste);
        if [attack_haste, spell_haste, rppm]
            .iter()
            .any(|&v| !v.is_finite() || v <= 0.)
        {
            return Err(Error::Stats);
        }
        let aura = spell(52437).ok_or(Error::Entry)?;
        let Some(Lifetime::Finite(duration)) = aura.timing.duration else {
            return Err(Error::Entry);
        };
        let icd = passive.timing.internal_ms.ok_or(Error::Entry)?;
        let cap = aura.max_stacks.ok_or(Error::Entry)?;
        if icd == 0 || duration == 0 || cap == 0 || aura.proc_percent.unwrap_or(0) < 100 {
            return Err(Error::Entry);
        }
        Ok(SuddenDeath {
            rppm,
            icd_ms: icd.try_into().map_err(|_| Error::Entry)?,
            duration_ms: duration.try_into().map_err(|_| Error::Entry)?,
            max_stacks: cap.try_into().map_err(|_| Error::Entry)?,
        })
    }
}

impl SuddenDeath {
    fn chance(&self, gap_ms: f64, blp_ms: f64) -> f64 {
        let per_ms = self.rppm / 60_000.;
        let protection = 1. + 3. * (blp_ms * per_ms - 1.5).max(0.);
        (gap_ms * per_ms * protection).min(1.)
    }

    // sc_warrior.cpp:1666,1706–1718. One check per foreground special
    // attack. Avatar and Recklessness derive from warrior_spell_t. Extra
    // hits, auto attacks and background actions never enter this list.
    fn eligible(action: Option<Action>) -> bool {
        match action {
            None | Some(Action::Avatar | Action::Recklessness) => false,
            Some(
                Action::Bladestorm
                | Action::Bloodbath
                | Action::Bloodthirst
                | Action::CrushingBlow
                | Action::Execute
                | Action::OdynsFury
                | Action::RagingBlow
                | Action::Rampage
                | Action::StormBolt
                | Action::ThunderBlast
                | Action::ThunderClap
                | Action::Whirlwind,
            ) => true,
        }
    }

    /// Conditional [no proc, proc] row. The caller chooses a legal action
    /// with the incoming stacks and supplies the time to the next decision.
    /// None denotes waiting. A zero interval permits same-time decisions.
    pub fn outcomes(
        &self,
        state: SuddenDeathState,
        action: Option<Action>,
        elapsed_ms: Ms,
    ) -> Result<[SuddenDeathOutcome; 2], Error> {
        if state.stacks > self.max_stacks
            || (state.stacks == 0) != (state.remaining_ms == 0)
            || state.remaining_ms > self.duration_ms
            || state.icd_ms > self.icd_ms
            || state.since_attempt_ms > GAP
            || state.blp_ms > BLP
        {
            return Err(Error::Stats);
        }
        // sim/proc_rng.cpp:48–76,100–119. The current gap is included
        // before evaluating protection. Blocked actions leave both clocks
        // based on the previous accepted attempt.
        let attempt = Self::eligible(action) && state.icd_ms == 0 && state.since_attempt_ms != 0;
        let gap = if attempt { state.since_attempt_ms } else { 0 };
        let blp = (state.blp_ms + u32::from(gap)).min(BLP);
        let p = self.chance(f64::from(gap), f64::from(blp));
        let dt = u16::try_from(elapsed_ms).unwrap_or(u16::MAX);
        let since_attempt_ms = (state.since_attempt_ms - gap).saturating_add(dt).min(GAP);
        let outcome = |proc: bool, probability| {
            // Aura 52437 lacks flags 436, 489 and 490. Full shared refresh
            // even at cap (buff.cpp:1635–1651,2229–2265,2540–2550).
            let (mut stacks, lifetime, icd) = if proc {
                (
                    state.stacks.saturating_add(1).min(self.max_stacks),
                    self.duration_ms,
                    self.icd_ms,
                )
            } else {
                (state.stacks, state.remaining_ms, state.icd_ms)
            };
            // sc_warrior.cpp:4534–4548. The proc follows the cast cost
            // and cooldown, then Execute decrements the resulting aura.
            let consumed = action == Some(Action::Execute) && stacks > 0;
            stacks -= u8::from(consumed);
            let remaining_ms = if stacks == 0 {
                0
            } else {
                lifetime.saturating_sub(dt)
            };
            SuddenDeathOutcome {
                probability,
                attempt,
                proc,
                consumed,
                next: SuddenDeathState {
                    stacks: if remaining_ms == 0 { 0 } else { stacks },
                    remaining_ms,
                    icd_ms: icd.saturating_sub(dt),
                    since_attempt_ms,
                    blp_ms: if proc { 0 } else { blp },
                },
            }
        };
        Ok([outcome(false, 1. - p), outcome(p > 0., p)])
    }
}

/// Variable-speed counterpart of the finite pull law. All four clocks
/// use real elapsed thirds of a microsecond. Even the largest one (1000 s
/// of bad-luck history) fits in a u32. No clock is rescaled by haste.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug, Default)]
pub(super) struct Dynamic {
    stacks: u8,
    remaining: u32,
    icd: u32,
    gap: u32,
    blp: u32,
}

impl Dynamic {
    pub(super) fn stacks(self) -> u8 {
        self.stacks
    }

    pub(super) fn advance(&mut self, thirds: u64) {
        let dt = thirds.min(u64::from(u32::MAX)) as u32;
        self.remaining = self.remaining.saturating_sub(dt);
        if self.remaining == 0 {
            self.stacks = 0;
        }
        self.icd = self.icd.saturating_sub(dt);
        self.gap = self.gap.saturating_add(dt).min(u32::from(GAP) * 3000);
    }

    /// Also used by an immediate or delayed Imminent Demise grant. It
    /// refreshes the shared aura at cap but leaves the natural ICD and
    /// both RPPM clocks alone. The caller resets Execute on either grant.
    pub(super) fn grant(&mut self, law: SuddenDeath) {
        self.stacks = self.stacks.saturating_add(1).min(law.max_stacks);
        self.remaining = u32::from(law.duration_ms) * 3000;
    }

    /// Execute checks the aura after both of its possible grants.
    pub(super) fn consume(&mut self) -> bool {
        if self.stacks == 0 {
            return false;
        }
        self.stacks -= 1;
        if self.stacks == 0 {
            self.remaining = 0;
        }
        true
    }

    /// [No natural grant, natural grant] at the instant of a foreground
    /// special, before consuming any charges. Pass the unscaled law from
    /// sudden_death_with_haste(1., 1.) and the current general haste time
    /// multiplier, including precombat haste but excluding swing bonuses.
    /// A delayed hit never adds an attempt.
    pub(super) fn attempts(
        mut self,
        mut law: SuddenDeath,
        action: Option<Action>,
        haste: f64,
    ) -> Result<[(Self, f64, bool); 2], Error> {
        law.rppm /= haste;
        if !law.rppm.is_finite() || law.rppm <= 0. {
            return Err(Error::Stats);
        }
        if !SuddenDeath::eligible(action) || self.icd > 0 || self.gap == 0 {
            return Ok([(self, 1., false), (self, 0., false)]);
        }
        // sim/proc_rng.cpp:48–76,100–119. Apply the rate at this instant
        // to the sum of the capped gaps, including the current gap.
        self.blp = (self.blp + self.gap).min(BLP * 3000);
        let p = law.chance(f64::from(self.gap) / 3000., f64::from(self.blp) / 3000.);
        self.gap = 0;
        let mut success = self;
        success.grant(law);
        success.icd = u32::from(law.icd_ms) * 3000;
        success.blp = 0;
        Ok([(self, 1. - p, false), (success, p, true)])
    }
}

/// The stationary age and gap use unhasted milliseconds. On a finite
/// horizon these same two fields hold the exact pull clocks below.
#[derive(Hash, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug, Default)]
pub(super) struct Age {
    pub stacks: u8,
    age: u16,
    gap: u16,
    /// Zero for stationary renewal, PULL for finite renewal. Imminent
    /// Demise stores twice the elapsed steps plus a low bit for the
    /// delayed Rampage hit. Stationary steps are full GCDs. PULL_EXTERNAL
    /// tags finite steps of a third of a GCD (at most 48 + 3 steps).
    external: u8,
    /// Unhinged may trigger Demise inside the interval. Its clock
    /// starts on the lattice and its tick offsets are integral ms.
    extra_ms: u16,
}

// On this lattice a third of a GCD is at least 250 ms. Capped BLP
// consists of at most 4000 ordinary steps plus at most 286 capped 3.5 s
// gaps. Store those counts separately to avoid rounding nonintegral GCDs.
// One u16 holds 12 bits of ordinary steps and 4 of current gap (<=14).
// The other holds 9 bits of capped gaps and 7 of aura age (12 s <=48).
const PULL: u8 = 1;
const PULL_EXTERNAL: u8 = 128;
const OLD: u16 = 127;
#[derive(Default, Clone, Copy)]
struct PullClock {
    age: u16,
    gap: u16,
    ordinary: u16,
    capped: u16,
}

impl PullClock {
    fn from_age(s: Age) -> Self {
        Self {
            age: s.age >> 9,
            gap: s.gap & 15,
            ordinary: s.gap >> 4,
            capped: s.age & 511,
        }
    }

    fn pack(self, stacks: u8) -> Age {
        debug_assert!(
            self.age <= OLD && self.gap < 16 && self.ordinary < 4096 && self.capped < 512
        );
        Age {
            stacks,
            age: self.age << 9 | self.capped,
            gap: self.ordinary << 4 | self.gap,
            external: PULL,
            extra_ms: 0,
        }
    }
}

#[derive(Clone, Copy, Default)]
pub(super) struct Branch {
    pub probability: f64,
    pub next: Age,
    pub attempt: bool,
    pub proc: bool,
    pub consumed: bool,
    pub active_seconds: f64,
}

/// Preserve the exact refractory period and short-gap probabilities. One
/// aura lifetime after a natural proc, use a geometric tail with the same
/// conditional mean for regular GCD opportunities. This preserves the
/// renewal rate under that schedule. Long-range correlations and the
/// projected hazard at irregular intervals remain approximations.
#[derive(Clone, Copy)]
pub(super) struct Renewal {
    law: SuddenDeath,
    gcd: Ms,
    gcd_us: u64,
    rampage_us: u64,
    us_per_unit: f64,
    age_cap: u16,
    gap_cap: u16,
    tail_per_ms: f64,
}

impl SuddenDeath {
    pub(super) fn renewal(self, gcd: Ms, micros: u64) -> Result<Renewal, Error> {
        let dt = micros as f64 / 1000.;
        let unit = micros as f64 / gcd as f64;
        let rate = self.rppm / 60_000.;
        let lifetime = f64::from(self.duration_ms);
        let gap = f64::from(GAP);
        let first = (f64::from(self.icd_ms) / dt).ceil();
        let cutoff = (lifetime / dt).ceil();
        // In the supported haste range, BLP is inactive throughout
        // the aura. The first accepted attempt spans the whole lockout.
        if gcd == 0
            || micros == 0
            || dt > gap
            || first >= cutoff
            || lifetime * rate > 1.5
            || !(rate > 0. && rate.is_finite())
            || lifetime * 1000. / unit > f64::from(u16::MAX)
        {
            return Err(Error::Stats);
        }
        let start = (first * dt).min(gap) + (cutoff - first) * dt;
        let mut survival = 1.;
        let mut mean = 0.;
        // The capped BLP law has finite support at normal Fury haste.
        // Sum the constant-hazard remainder analytically if the cap binds.
        let limit = (f64::from(BLP) / dt).ceil() as u32;
        for i in 0..=limit {
            let elapsed = (start + f64::from(i) * dt).min(f64::from(BLP));
            let p = (dt * rate * (1. + 3. * (elapsed * rate - 1.5).max(0.))).min(1.);
            if elapsed >= f64::from(BLP) || p == 1. {
                mean += survival / p;
                break;
            }
            mean += survival;
            survival *= 1. - p;
        }
        let fourth = spell(184367)
            .and_then(|s| {
                s.effects
                    .iter()
                    .find(|e| e.index == 5 && e.trigger == 201363)
            })
            .ok_or(Error::Entry)?;
        Ok(Renewal {
            law: self,
            gcd,
            gcd_us: micros,
            rampage_us: 1000 * u64::from(fourth.delay_ms),
            us_per_unit: unit,
            age_cap: (lifetime * 1000. / unit).ceil() as u16,
            gap_cap: (gap * 1000. / unit).ceil() as u16,
            tail_per_ms: 1. / (dt * mean),
        })
    }
}

impl Renewal {
    fn is_pull(self, s: Age) -> bool {
        // At 1500 unhasted ms per GCD, the u16 stationary lifetime
        // spans at most 44 GCDs plus one for the delayed grant. Smaller
        // stationary grids can use the high bit for ordinary expiry.
        s.external == PULL || (self.gcd == 1500 && s.external >= PULL_EXTERNAL)
    }

    /// At the pull no proc has occurred, so the ICD is ready but the
    /// RPPM gap is zero. Only eligible attempts later than t=0 count.
    pub(super) fn pull(&self) -> Age {
        PullClock {
            age: OLD,
            ..PullClock::default()
        }
        .pack(0)
    }

    /// Keep the full bad-luck history for a finite sequence. The short
    /// and long gaps below are measured in thirds of a microsecond.
    fn pull_row(self, s: Age, action: Option<Action>, delta: Ms) -> Result<[Branch; 2], Error> {
        let unit = self.gcd_us;
        if self.gcd != 1500
            || !(750_000..=3_500_000).contains(&unit)
            || self.law.duration_ms > 12_000
            || self.law.icd_ms > self.law.duration_ms
            || !delta.is_multiple_of(500)
            || s.stacks > self.law.max_stacks
        {
            return Err(Error::Stats);
        }
        let external = if s.external == PULL {
            None
        } else {
            let remaining = self.remaining_thirds(s);
            let partial_wait = action.is_none() && matches!(delta, 500 | 1000);
            if (delta != self.gcd && !partial_wait) || s.external < PULL_EXTERNAL || remaining == 0
            {
                return Err(Error::Stats);
            }
            Some(remaining)
        };
        let dt = u16::try_from(delta / 500).map_err(|_| Error::Stats)?;
        let limit = u64::from(GAP) * 3000;
        let mut clock = PullClock::from_age(s);
        let age = u64::from(clock.age) * unit;
        let gap = u64::from(clock.gap) * unit;
        let attempt =
            SuddenDeath::eligible(action) && age >= u64::from(self.law.icd_ms) * 3000 && gap > 0;
        let chance = if attempt {
            if gap >= limit {
                clock.capped += 1;
            } else {
                clock.ordinary += clock.gap;
            }
            clock.gap = 0;
            let blp = u64::from(clock.capped) * limit + u64::from(clock.ordinary) * unit;
            if blp >= u64::from(BLP) * 3000 {
                // All further failed attempts see the same capped history.
                clock.capped = BLP.div_ceil(u32::from(GAP)) as u16;
                clock.ordinary = 0;
            }
            self.law.chance(
                gap.min(limit) as f64 / 3000.,
                (blp as f64 / 3000.).min(f64::from(BLP)),
            )
        } else {
            0.
        };
        let lifetime = u64::from(self.law.duration_ms) * 3000;
        let incoming = external.unwrap_or(lifetime.saturating_sub(age));
        let term = |proc: bool, probability: f64| {
            let mut next = if proc { PullClock::default() } else { clock };
            let remaining = if proc { lifetime } else { incoming };
            let mut stacks = (s.stacks + u8::from(proc)).min(self.law.max_stacks);
            let consumed = action == Some(Action::Execute) && stacks != 0;
            stacks -= u8::from(consumed);
            let elapsed = u64::from(dt) * unit;
            let active = if stacks == 0 {
                0
            } else {
                remaining.min(elapsed)
            };
            if remaining <= elapsed {
                stacks = 0;
            }
            next.age = next.age.saturating_add(dt).min(OLD);
            next.gap = next.gap.saturating_add(dt).min(limit.div_ceil(unit) as u16);
            let mut next = next.pack(stacks);
            if external.is_some() && !proc && stacks > 0 {
                next.external = s
                    .external
                    .checked_add(2 * dt as u8)
                    .ok_or(Error::Overflow)?;
                next.extra_ms = s.extra_ms;
            }
            Ok::<_, Error>(Branch {
                probability,
                proc,
                attempt,
                consumed,
                active_seconds: active as f64 / 3e6,
                next,
            })
        };
        Ok([term(false, 1. - chance)?, term(chance > 0., chance)?])
    }

    /// Time left in thirds of a microsecond. The two possible grant
    /// offsets are zero and Rampage's fourth hit (sc_warrior.cpp:5723,5798).
    /// Keep the fractional remainder through the comparison at that hit.
    fn remaining_thirds(self, s: Age) -> u64 {
        if s.stacks == 0 {
            return 0;
        }
        let duration = u64::from(self.law.duration_ms) * 1000;
        if s.external == 0 {
            return 3 * duration
                .saturating_sub((f64::from(s.age) * self.us_per_unit).round() as u64);
        }
        if s.external == PULL {
            let age = u64::from(PullClock::from_age(s).age) * self.gcd_us;
            return (3 * duration).saturating_sub(age);
        }
        let steps = if self.is_pull(s) {
            u64::from((s.external & !PULL_EXTERNAL) >> 1)
        } else {
            3 * u64::from(s.external >> 1)
        };
        let delay = if s.external & 1 == 0 {
            0
        } else {
            self.rampage_us
        };
        (3 * (duration + delay + 1000 * u64::from(s.extra_ms))).saturating_sub(steps * self.gcd_us)
    }

    /// One forced grant at `at` thirds of a microsecond in this decision.
    /// The caller already resolved natural RPPM once on the parent. There
    /// can be at most two eligible background strikes in an interval, so
    /// there can be at most one third-strike grant here.
    pub(super) fn background_grant(
        self,
        incoming: Age,
        branch: Branch,
        start_degree: u64,
        degrees: u64,
        at: u64,
    ) -> Result<Age, Error> {
        if !self.is_pull(incoming)
            || !self.is_pull(branch.next)
            || start_degree >= 8
            || !(1..=3).contains(&degrees)
            || at > degrees * self.gcd_us
            || branch.consumed
        {
            return Err(Error::Stats);
        }
        let mut next = branch.next;
        let old = if branch.proc || self.remaining_thirds(incoming) > at {
            incoming.stacks
        } else {
            0
        };
        next.stacks = (old + u8::from(branch.proc) + 1).min(self.law.max_stacks);
        let offset = start_degree * self.gcd_us + at;
        // The last tick can be clipped to the lattice. Store a pure
        // degree age in that case, even if it is zero at the next row.
        let mut elapsed = start_degree + degrees;
        if offset.is_multiple_of(self.gcd_us) {
            elapsed -= offset / self.gcd_us;
            next.extra_ms = 0;
        } else {
            if !offset.is_multiple_of(3000) {
                return Err(Error::Stats);
            }
            next.extra_ms = (offset / 3000).try_into().map_err(|_| Error::Overflow)?;
        }
        next.external = PULL_EXTERNAL + 2 * elapsed as u8;
        if self.remaining_thirds(next) == 0 {
            return Err(Error::Stats);
        }
        Ok(next)
    }

    fn remaining_us(self, s: Age) -> u64 {
        self.remaining_thirds(s) / 3
    }

    /// Conditional on the caller's Imminent Demise counter reaching its
    /// threshold. The caller also resets Execute's cooldown on this grant.
    /// Only the ordinary RPPM proc sets Branch.proc or restarts its clocks
    /// (sc_warrior.cpp:1712–1717,2427–2434).
    pub(super) fn with_demise(
        self,
        s: Age,
        action: Option<Action>,
        delta: Ms,
        delay_us: u64,
    ) -> Result<[Branch; 2], Error> {
        let offset = match action {
            Some(
                Action::Bloodthirst | Action::RagingBlow | Action::CrushingBlow | Action::Execute,
            ) => 0,
            Some(Action::Rampage) => self.rampage_us,
            _ => return Err(Error::Entry),
        };
        let duration = u64::from(self.law.duration_ms) * 1000;
        if delta != self.gcd
            || delay_us != offset
            || delay_us > self.gcd_us
            || (duration + delay_us).div_ceil(self.gcd_us) > 127
        {
            return Err(Error::Stats);
        }
        let mut branches = self.row(s, action, delta)?;
        let delay = 3 * delay_us;
        for b in &mut branches {
            // The RPPM grant is at cast time. The old stacks can expire
            // between the cast and the extra Rampage grant.
            let remaining = if b.proc {
                3 * duration
            } else {
                self.remaining_thirds(s)
            };
            let old = if remaining > delay { s.stacks } else { 0 };
            let available = (old + u8::from(b.proc) + 1).min(self.law.max_stacks);
            // sc_warrior.cpp:4534–4548: both grants precede the decrement.
            b.consumed = action == Some(Action::Execute);
            b.next.stacks = available - u8::from(b.consumed);
            let active = if b.next.stacks > 0 {
                self.gcd_us - delay_us
            } else {
                0
            };
            b.active_seconds = (remaining.min(delay) + 3 * active) as f64 / 3e6;
            let delayed = u8::from(delay_us > 0);
            b.next.extra_ms = 0;
            b.next.external = if self.is_pull(s) {
                // A simultaneous natural grant already carries the same
                // expiry. Otherwise keep a separate clock even at cap.
                if b.next.stacks == 0 || (delay_us == 0 && b.proc) {
                    PULL
                } else {
                    PULL_EXTERNAL | (2 * 3 + delayed)
                }
            } else if b.next.stacks == 0 || (delay_us == 0 && Ms::from(b.next.age) == delta) {
                0
            } else {
                2 + delayed
            };
        }
        Ok(branches)
    }

    pub(super) fn row(
        self,
        s: Age,
        action: Option<Action>,
        delta: Ms,
    ) -> Result<[Branch; 2], Error> {
        if self.is_pull(s) {
            return self.pull_row(s, action, delta);
        }
        let dt = u16::try_from(delta).map_err(|_| Error::Stats)?;
        if s.stacks > self.law.max_stacks
            || (s.external != 0
                && (delta != self.gcd || s.external < 2 || self.remaining_us(s) == 0))
        {
            return Err(Error::Stats);
        }
        let age_ms = f64::from(s.age) * self.us_per_unit / 1000.;
        let gap_ms = (f64::from(s.gap) * self.us_per_unit / 1000.).min(f64::from(GAP));
        let attempt =
            SuddenDeath::eligible(action) && age_ms >= f64::from(self.law.icd_ms) && gap_ms > 0.;
        let hazard = if s.age >= self.age_cap {
            self.tail_per_ms
        } else {
            self.law.rppm / 60_000.
        };
        let chance = if attempt {
            (gap_ms * hazard).min(1.)
        } else {
            0.
        };
        let term = |proc: bool, probability: f64| {
            let mut stacks = (s.stacks + u8::from(proc)).min(self.law.max_stacks);
            let consumed = action == Some(Action::Execute) && stacks != 0;
            stacks -= u8::from(consumed);
            let age = (if proc { 0 } else { s.age })
                .saturating_add(dt)
                .min(self.age_cap);
            let gap = (if attempt { 0 } else { s.gap })
                .saturating_add(dt)
                .min(self.gap_cap);
            let mut external = 0;
            let active_seconds = if stacks == 0 {
                0.
            } else if s.external != 0 && !proc {
                let remaining = self.remaining_us(s);
                if remaining > self.gcd_us {
                    external = s.external + 2;
                } else {
                    stacks = 0;
                }
                remaining.min(self.gcd_us) as f64 / 1e6
            } else {
                let remaining = f64::from(self.law.duration_ms) - if proc { 0. } else { age_ms };
                if age >= self.age_cap {
                    stacks = 0;
                }
                (remaining.max(0.) * 0.001).min(f64::from(dt) * self.us_per_unit / 1e6)
            };
            Branch {
                probability,
                proc,
                attempt,
                consumed,
                active_seconds,
                next: Age {
                    stacks,
                    age,
                    gap,
                    external,
                    extra_ms: 0,
                },
            }
        };
        Ok([term(false, 1. - chance), term(true, chance)])
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::markov::{self, Outcome};

    fn demise(gcd_us: u64) -> Renewal {
        let f = Fury::new(&[(112301, 1), (117385, 1), (117411, 1)]).unwrap();
        let haste = gcd_us as f64 / 1_500_000.;
        f.sudden_death_with_haste(haste, haste)
            .unwrap()
            .renewal(1500, gcd_us)
            .unwrap()
    }

    #[test]
    fn dynamic_matches_pull_through_delayed_grants_and_double_grant_consumption() {
        let base = demise(1_500_000).law;
        let fixed = demise(1_281_011);
        let haste = fixed.gcd_us as f64 / 1_500_000.;
        let mut compact = fixed.pull();
        let mut exact = Dynamic::default();
        for i in 0..180 {
            let (action, delay) = match i % 9 {
                0 => (Some(Action::Rampage), Some(fixed.rampage_us)),
                1 => (Some(Action::Execute), Some(0)),
                2 => (Some(Action::Execute), None),
                3..=5 => (None, None),
                _ => (Some(Action::Bloodthirst), None),
            };
            let branches = if let Some(us) = delay {
                fixed.with_demise(compact, action, 1500, us).unwrap()
            } else {
                fixed.row(compact, action, 1500).unwrap()
            };
            let mut rows = exact.attempts(base, action, haste).unwrap();
            for ((s, p, proc), edge) in rows.iter_mut().zip(branches) {
                assert_eq!((*p, *proc), (edge.probability, edge.proc));
                let at = 3 * delay.unwrap_or(0);
                s.advance(at);
                if delay.is_some() {
                    s.grant(base);
                }
                assert_eq!(
                    action == Some(Action::Execute) && s.consume(),
                    edge.consumed
                );
                s.advance(3 * fixed.gcd_us - at);
                assert_eq!(s.stacks(), edge.next.stacks);
                assert_eq!(u64::from(s.remaining), fixed.remaining_thirds(edge.next));
            }
            let pick = usize::from((i % 37 == 1 || rows[0].1 == 0.) && rows[1].2);
            exact = rows[pick].0;
            compact = branches[pick].next;
        }
    }

    #[test]
    fn dynamic_uses_current_haste_on_the_entire_capped_drought() {
        let base = demise(1_500_000).law;
        let action = Some(Action::Bloodthirst);
        let mut s = Dynamic::default();
        for i in 0..300 {
            s.advance(100_000_000);
            let haste = if i % 2 == 0 { 0.8 } else { 1. };
            let [miss, hit] = s.attempts(base, action, haste).unwrap();
            let accumulated = ((i + 1) as f64 * 3500.).min(1e6);
            let law = SuddenDeath {
                rppm: base.rppm / haste,
                ..base
            };
            assert_eq!(hit.1, law.chance(3500., accumulated));
            s = miss.0;
        }
        assert_eq!(s.blp, BLP * 3000);
        for bad in [0., f64::INFINITY, f64::NAN, -1.] {
            assert!(s.attempts(base, action, bad).is_err());
        }
    }

    #[test]
    fn dynamic_delayed_grant_after_a_faster_gcd_keeps_fractional_icd_and_gap() {
        let base = demise(1_500_000).law;
        let action = Some(Action::Rampage);
        let mut s = Dynamic::default();
        s.advance(1);
        let (natural, p, _) = s.attempts(base, action, 1.).unwrap()[1];
        assert!(p > 0.);
        s = natural;
        let lock = u64::from(base.icd_ms) * 3000;
        s.advance(750_000 * 3);
        // The next Execute consumes the natural grant before hand four.
        let [blocked, _] = s.attempts(base, Some(Action::Execute), 0.5).unwrap();
        assert_eq!(blocked, (s, 1., false));
        assert!(s.consume());
        s.advance(150_000 * 3);
        s.grant(base);
        assert_eq!(s.stacks(), 1);
        s.advance(lock - 900_000 * 3 - 1);
        assert_eq!(s.attempts(base, action, 0.7).unwrap()[0], (s, 1., false));
        s.advance(1);
        let [miss, hit] = s.attempts(base, action, 0.7).unwrap();
        assert!(hit.2);
        let gap = f64::from(base.icd_ms.min(GAP));
        assert_eq!(hit.1, (base.rppm / 0.7 / 60_000.) * gap);
        assert_eq!(hit.0.stacks(), 2);
        assert_eq!(miss.0.stacks(), 1);
        let mut end = miss.0;
        end.advance(u64::from(end.remaining) - 1);
        assert_eq!(end.stacks(), 1);
        end.advance(1);
        assert!(!end.consume());
        end.advance(u64::MAX);
        assert_eq!(end.gap, u32::from(GAP) * 3000);
    }

    #[test]
    fn pull_has_no_icd_until_the_first_success() {
        let law = demise(1_281_011);
        let action = Some(Action::Bloodbath);
        let [first, _] = law.row(law.pull(), action, 1500).unwrap();
        assert!(!first.attempt);
        let [miss, hit] = law.row(first.next, action, 1500).unwrap();
        assert!(miss.attempt && hit.proc);
        assert!((hit.probability - 1.281011 * law.law.rppm / 60.).abs() < 1e-14);
        assert_eq!(hit.next.stacks, 1);
        assert!(law.row(miss.next, action, 1500).unwrap()[0].attempt);
        let locked = law.row(hit.next, action, 1500).unwrap()[0];
        assert!(!locked.attempt);
        let later = law.row(locked.next, action, 1500).unwrap()[0];
        assert!(!later.attempt);
        let [_, proc] = law.row(later.next, Some(Action::Execute), 1500).unwrap();
        assert!(proc.attempt && proc.proc && proc.consumed);
        assert_eq!(proc.next.stacks, 1);
        assert!((proc.probability - 3.5 * law.law.rppm / 60.).abs() < 1e-14);
        assert!(matches!(
            law.with_demise(law.pull(), action, 1500, 0),
            Err(Error::Entry)
        ));
        assert!(law.row(law.pull(), action, 501).is_err());
    }

    #[test]
    fn pull_demise_preserves_the_full_natural_attempt_history() {
        let law = demise(1_281_011);
        let mut natural = law.pull();
        let mut joint = law.pull();
        let mut protected = false;
        // Keep the same outcomes through a drought and an eventual
        // success. Interleave capped and short gaps plus grants on ICD.
        for i in 0..70 {
            let grant = i % 3 == 0;
            let action = if grant || i % 8 < 4 {
                Some(Action::Bloodthirst)
            } else {
                None
            };
            let base = law.row(natural, action, 1500).unwrap();
            let added = if grant {
                law.with_demise(joint, action, 1500, 0).unwrap()
            } else {
                law.row(joint, action, 1500).unwrap()
            };
            for (a, b) in base.into_iter().zip(added) {
                assert_eq!((a.attempt, a.proc), (b.attempt, b.proc));
                assert_eq!(a.probability, b.probability);
                assert_eq!((a.next.age, a.next.gap), (b.next.age, b.next.gap));
                if grant {
                    assert_eq!(law.remaining_us(b.next), 12_000_000 - law.gcd_us);
                }
            }
            if i == 0 {
                assert!(!added[0].attempt);
                assert_eq!(added[0].next.stacks, 1);
            }
            if i == 1 {
                assert!(added[0].attempt);
                assert_eq!(added[1].next.stacks, 2);
                assert_eq!(added[1].next.external, PULL);
            }
            if i == 66 {
                assert!(!added[0].attempt);
            }
            protected |= added[1].probability > 3.5 * law.law.rppm / 60.;
            let select = usize::from(i == 65);
            assert!(added[select].probability > 0.);
            natural = base[select].next;
            joint = added[select].next;
        }
        assert!(protected);
    }

    #[test]
    fn pull_execute_spends_one_stack_after_both_grants() {
        let law = demise(1_500_000);
        let execute = Some(Action::Execute);
        let [first, _] = law.with_demise(law.pull(), execute, 1500, 0).unwrap();
        assert!(first.consumed && !first.attempt);
        assert_eq!((first.next.stacks, first.active_seconds), (0, 0.));
        let [miss, both] = law.with_demise(first.next, execute, 1500, 0).unwrap();
        assert!(miss.attempt && miss.consumed && both.proc && both.consumed);
        assert_eq!((miss.next.stacks, both.next.stacks), (0, 1));
        assert_eq!(law.remaining_us(both.next), 10_500_000);
        let [locked, _] = law.with_demise(both.next, execute, 1500, 0).unwrap();
        assert!(locked.consumed && !locked.attempt);
        assert_eq!(locked.next.stacks, 1);
        assert_eq!(law.remaining_us(locked.next), 10_500_000);
        let [miss, hit] = law.with_demise(locked.next, execute, 1500, 0).unwrap();
        assert!(miss.attempt && hit.proc);
        assert_eq!((miss.next.stacks, hit.next.stacks), (1, 1));
        assert_eq!(law.remaining_us(hit.next), 10_500_000);
    }

    #[test]
    fn pull_rampage_checks_shared_expiry_before_the_delayed_hit() {
        let action = Some(Action::Rampage);
        for gcd in [1_499_999, 1_500_000, 1_500_001] {
            let law = demise(gcd);
            let delay = law.rampage_us;
            let [first, _] = law.with_demise(law.pull(), action, 1500, delay).unwrap();
            assert_eq!(first.active_seconds, (gcd - delay) as f64 / 1e6);
            let mut s = first.next;
            for _ in 1..8 {
                s = law.row(s, None, 1500).unwrap()[0].next;
            }
            let remaining = 12_000_000 + delay - 8 * gcd;
            assert_eq!(law.remaining_us(s), remaining);
            assert!(law.row(s, action, 500).is_err());
            assert!(law.with_demise(s, action, 1000, delay).is_err());
            let wait = law.row(s, None, 500).unwrap()[0];
            assert_eq!(law.remaining_thirds(wait.next), 3 * remaining - gcd);
            let end = law.row(wait.next, None, 1000).unwrap()[0];
            assert_eq!(end.active_seconds, (3 * remaining - gcd) as f64 / 3e6);
            assert_eq!((end.next.stacks, end.next.external), (0, PULL));
            let [expired, natural] = law.row(s, action, 1500).unwrap();
            assert_eq!(expired.active_seconds, remaining as f64 / 1e6);
            assert_eq!((expired.next.stacks, expired.next.external), (0, PULL));
            assert_eq!(law.remaining_us(natural.next), 12_000_000 - gcd);
            let [refresh, both] = law.with_demise(s, action, 1500, delay).unwrap();
            assert_eq!(refresh.next.stacks, 1 + u8::from(remaining > delay));
            assert_eq!(
                refresh.active_seconds,
                (remaining.min(delay) + gcd - delay) as f64 / 1e6
            );
            assert!(both.proc);
            assert_eq!(both.next.stacks, 2);
            assert_eq!(both.active_seconds, gcd as f64 / 1e6);
            for branch in [refresh, both] {
                assert_eq!(law.remaining_us(branch.next), 12_000_000 + delay - gcd);
            }
        }
    }

    #[test]
    fn pull_delayed_grant_survives_two_intervals_and_a_partial_wait() {
        let law = demise(1_281_011);
        let rampage = Some(Action::Rampage);
        let [first, _] = law
            .with_demise(law.pull(), rampage, 1500, law.rampage_us)
            .unwrap();
        let mut state = first.next;
        for action in [Action::Bladestorm, Action::StormBolt] {
            let miss = law.row(state, Some(action), 1500).unwrap()[0];
            assert!(miss.attempt && !miss.proc);
            state = miss.next;
        }
        let wait = law.row(state, None, 1000).unwrap()[0];
        assert!(!wait.attempt);
        assert_eq!(wait.active_seconds, (2 * law.gcd_us) as f64 / 3e6);
        assert_eq!(
            law.remaining_thirds(wait.next),
            3 * 12_900_000 - 11 * law.gcd_us
        );
        let rest = law.row(wait.next, None, 500).unwrap()[0];
        assert_eq!(rest.next, law.row(state, None, 1500).unwrap()[0].next);
        let [_, proc] = law.row(wait.next, Some(Action::Bloodthirst), 1500).unwrap();
        assert!(proc.proc);
        assert_eq!((proc.next.stacks, proc.next.external), (2, PULL));
    }

    #[test]
    fn pull_fractional_expiry_compares_both_grants_to_the_fourth_hit() {
        let rampage = Some(Action::Rampage);
        for forced in [false, true] {
            // At 25 thirds the old aura expires exactly at the new hit
            // for the center GCD. Also check sub-microsecond overlaps.
            let tie = if forced { 1_440_000 } else { 1_332_000 };
            let near: (Ms, u64, i64) = if forced {
                (37, 972_973, -1)
            } else {
                (23, 1_447_826, 2)
            };
            for (steps, gcd, overlap) in [(25, tie - 1, 25), (25, tie, 0), (25, tie + 1, -25), near]
            {
                let law = demise(gcd);
                let delay = law.rampage_us;
                let mut s = if forced {
                    law.with_demise(law.pull(), rampage, 1500, delay).unwrap()[0].next
                } else {
                    let ready = law.row(law.pull(), None, 1500).unwrap()[0].next;
                    law.row(ready, Some(Action::Bloodthirst), 1500).unwrap()[1].next
                };
                for _ in 1..steps / 3 {
                    s = law.row(s, None, 1500).unwrap()[0].next;
                }
                s = law.row(s, None, 500 * (steps % 3)).unwrap()[0].next;
                assert_eq!(law.remaining_thirds(s) as i64, 3 * delay as i64 + overlap);
                let [extra, both] = law.with_demise(s, rampage, 1500, delay).unwrap();
                assert_eq!(extra.next.stacks, 1 + u8::from(overlap > 0));
                assert_eq!(
                    extra.active_seconds,
                    (3 * gcd as i64 + overlap.min(0)) as f64 / 3e6
                );
                assert!(both.proc);
                assert_eq!(both.next.stacks, 2);
                assert_eq!(both.active_seconds, gcd as f64 / 1e6);
            }
        }
    }

    #[test]
    fn pull_matches_the_full_rppm_law_across_long_gaps_and_execute() {
        let law = demise(1_200_000);
        let mut compact = law.pull();
        let mut exact = SuddenDeathState::default();
        let mut protected = false;
        // Include long droughts, partial waits, untriggerable actions
        // and a success followed by an ICD. No sampled outcomes.
        for i in 0..400 {
            let action = match i % 8 {
                1 => Some(Action::Recklessness),
                2 | 4 => None,
                5 => Some(Action::Execute),
                _ => Some(Action::Bloodthirst),
            };
            let delta = [1500, 0, 1000, 1500, 3000, 1500, 1500, 1500][i % 8];
            let dt = delta * 4 / 5;
            let a = law.row(compact, action, delta).unwrap();
            let b = law.law.outcomes(exact, action, dt).unwrap();
            for (x, y) in a.into_iter().zip(b) {
                assert_eq!(
                    (x.attempt, x.proc, x.consumed),
                    (y.attempt, y.proc, y.consumed)
                );
                assert!((x.probability - y.probability).abs() < 1e-14);
                assert_eq!(x.next.stacks, y.next.stacks);
                let active = if y.proc || exact.stacks > 0 {
                    let lifetime = if y.proc {
                        law.law.duration_ms
                    } else {
                        exact.remaining_ms
                    };
                    let count = (exact.stacks + u8::from(y.proc)).min(law.law.max_stacks);
                    if count > u8::from(y.consumed) {
                        dt.min(u64::from(lifetime))
                    } else {
                        0
                    }
                } else {
                    0
                };
                assert!((x.active_seconds - active as f64 / 1000.).abs() < 1e-14);
            }
            protected |= exact.blp_ms as f64 * law.law.rppm / 60_000. > 1.5 && b[1].attempt;
            let select = usize::from((i % 83 == 0 || b[0].probability == 0.) && b[1].proc);
            compact = a[select].next;
            exact = b[select].next;
        }
        assert!(protected);
    }

    #[test]
    fn pull_blp_saturates_for_both_capped_and_short_gap_histories() {
        let mut law = demise(750_000);
        law.law.rppm = 0.1;
        let action = Some(Action::Bloodthirst);
        for (dt, ms) in [(500, 250.), (7500, 3500.)] {
            let mut s = law.pull();
            for _ in 0..5000 {
                s = law.row(s, action, dt).unwrap()[0].next;
            }
            let next = law.row(s, action, dt).unwrap();
            assert_eq!(next[0].next, s);
            assert_eq!(next[1].probability, law.law.chance(ms, f64::from(BLP)));
        }
    }

    #[test]
    fn background_grants_keep_real_tick_offset_and_natural_history() {
        let unit = 1_281_011;
        let law = demise(unit);
        let s = law.pull();
        let miss = law.row(s, None, 1000).unwrap()[0];
        let at = 3 * 2_985_000 - 6 * unit;
        let grant = law.background_grant(s, miss, 6, 2, at).unwrap();
        assert_eq!((grant.age, grant.gap), (miss.next.age, miss.next.gap));
        let left = 36_000_000 + 3 * 2_985_000 - 8 * unit;
        assert_eq!(law.remaining_thirds(grant), left);
        let old = law.row(grant, Some(Action::Bloodthirst), 1500).unwrap()[0].next;
        assert_eq!(law.remaining_thirds(old), left - 3 * unit);
        let refreshed = law
            .with_demise(old, Some(Action::Rampage), 1500, 900_000)
            .unwrap()[0]
            .next;
        assert_eq!(refreshed.extra_ms, 0);
        assert_eq!(
            law.remaining_thirds(refreshed),
            36_000_000 + 2_700_000 - 3 * unit
        );
        let last = law.background_grant(s, miss, 6, 2, 2 * unit).unwrap();
        assert_eq!(law.remaining_thirds(last), 36_000_000);
        assert_eq!(
            law.row(last, Some(Action::Execute), 1500).unwrap()[0]
                .next
                .stacks,
            0
        );
        assert!(law.background_grant(s, miss, 6, 2, 2 * unit + 1).is_err());
    }

    #[test]
    fn demise_grants_do_not_restart_the_natural_lockout_gap_or_tail() {
        assert_eq!(std::mem::size_of::<Age>(), 8);
        let law = demise(1_500_000);
        let action = Some(Action::Bloodthirst);
        for age in [1500, 3000, law.age_cap] {
            let s = Age {
                age,
                gap: 1500,
                ..Age::default()
            };
            let original = law.row(s, action, 1500).unwrap();
            let added = law.with_demise(s, action, 1500, 0).unwrap();
            for (base, extra) in original.into_iter().zip(added) {
                assert_eq!(extra.probability, base.probability);
                assert_eq!((extra.attempt, extra.proc), (base.attempt, base.proc));
                assert_eq!(
                    (extra.next.age, extra.next.gap),
                    (base.next.age, base.next.gap)
                );
                assert_eq!(extra.next.stacks, 1 + u8::from(extra.proc));
                assert_eq!(law.remaining_us(extra.next), 10_500_000);
                assert_eq!(extra.active_seconds, 1.5);
            }
            // Even a grant during the lockout allows an attempt as soon
            // as 3 s have passed since the original natural proc.
            let [miss, hit] = law.row(added[0].next, action, 1500).unwrap();
            assert!(miss.attempt);
            assert_eq!(law.remaining_us(miss.next), 9_000_000);
            assert_eq!(law.remaining_us(hit.next), 10_500_000);
            assert_eq!(hit.next.external, 0);
            assert_eq!(
                hit.probability,
                law.row(original[0].next, action, 1500).unwrap()[1].probability
            );
        }
    }

    #[test]
    fn execute_consumes_one_after_both_grants_at_the_cap() {
        use crate::{critical::CriticalDamage, fury::execute::ExecuteState};
        let f = Fury::new(&[(112301, 1), (117385, 1), (117411, 1)]).unwrap();
        let stats = f.precombat("dwarf", &[], false).unwrap();
        let law = demise(1_500_000);
        for stacks in 0..=2 {
            let s = Age {
                age: 4500,
                gap: 1500,
                stacks,
                ..Age::default()
            };
            for branch in law.with_demise(s, Some(Action::Execute), 1500, 0).unwrap() {
                let cast = f
                    .execute(
                        &stats,
                        [100., 90.],
                        CriticalDamage::default(),
                        ExecuteState {
                            sudden_death: stacks,
                            sudden_death_proc: branch.proc,
                            imminent_demise_proc: true,
                            ..ExecuteState::default()
                        },
                    )
                    .unwrap();
                assert!(branch.consumed && cast.consumes_sudden_death);
                assert_eq!(branch.next.stacks, cast.sudden_death_remaining);
                let up = stacks != 0 || branch.proc;
                assert_eq!(branch.next.stacks, u8::from(up));
                assert_eq!(branch.active_seconds, if up { 1.5 } else { 0. });
                assert_eq!(
                    law.remaining_us(branch.next),
                    if up { 10_500_000 } else { 0 }
                );
            }
        }
    }

    #[test]
    fn rampage_includes_only_overlap_before_the_delayed_refresh() {
        let law = demise(1_281_011);
        let action = Some(Action::Rampage);
        // After nine intervals 470,901 us of the old aura remain. Both
        // stacks expire before Rampage's last hit at 900,000 us.
        let s = Age {
            age: 13500,
            gap: 1500,
            stacks: 2,
            ..Age::default()
        };
        let [miss, both] = law.with_demise(s, action, 1500, 900_000).unwrap();
        assert_eq!(miss.next.stacks, 1);
        assert_eq!(miss.active_seconds, 0.851912);
        assert_eq!(both.next.stacks, 2);
        assert_eq!(both.active_seconds, 1.281011);
        for b in [miss, both] {
            assert_eq!(law.remaining_us(b.next), 11_618_989);
        }
        let empty = Age {
            age: law.age_cap,
            gap: 1500,
            ..Age::default()
        };
        let [only, paired] = law.with_demise(empty, action, 1500, 900_000).unwrap();
        assert_eq!(only.active_seconds, 0.381011);
        assert_eq!(paired.active_seconds, 1.281011);
        assert_eq!((only.next.stacks, paired.next.stacks), (1, 2));
    }

    #[test]
    fn shared_expiry_at_the_delayed_hit_and_invalid_intervals() {
        let law = demise(1_500_000);
        let s = Age {
            age: law.age_cap,
            gap: 1500,
            stacks: 2,
            external: 2 * 8 + 1,
            extra_ms: 0,
        };
        let rampage = Some(Action::Rampage);
        assert_eq!(law.remaining_us(s), 900_000);
        let [expired, _] = law.row(s, rampage, 1500).unwrap();
        assert_eq!(expired.active_seconds, 0.9);
        assert_eq!((expired.next.stacks, expired.next.external), (0, 0));
        let [fresh, _] = law.with_demise(s, rampage, 1500, 900_000).unwrap();
        assert_eq!(fresh.next.stacks, 1);
        assert_eq!(fresh.active_seconds, 1.5);
        assert!(law.with_demise(s, rampage, 1500, 0).is_err());
        assert!(law.with_demise(s, None, 1500, 0).is_err());
        assert!(law.row(s, rampage, 1000).is_err());
        assert!(demise(800_000)
            .with_demise(Age::default(), rampage, 1500, 900_000)
            .is_err());
    }

    #[test]
    fn condensed_tail_preserves_regular_attempt_rate_and_non_consumed_uptime() {
        let f = Fury::new(&[(112301, 1)]).unwrap();
        for dt in [1500, 1250, 1200, 1000, 900] {
            let haste = dt as f64 / 1500.;
            let law = f.sudden_death_with_haste(haste, haste).unwrap();
            let compact = law.renewal(1500, dt * 1000).unwrap();
            let action = Some(Action::Whirlwind);
            let seconds = dt as f64 / 1000.;
            let exact = markov::stationary(SuddenDeathState::default(), |s| {
                law.outcomes(s, action, dt)
                    .unwrap()
                    .into_iter()
                    .map(|o| {
                        let active = if o.proc {
                            seconds
                        } else {
                            seconds.min(f64::from(s.remaining_ms) * 0.001)
                        };
                        Outcome {
                            next: o.next,
                            probability: o.probability,
                            seconds,
                            rewards: [o.proc as u8 as f64, o.attempt as u8 as f64, active],
                        }
                    })
                    .collect()
            })
            .unwrap();
            let reduced = markov::stationary(Age::default(), |s| {
                compact
                    .row(s, action, 1500)
                    .unwrap()
                    .into_iter()
                    .map(|o| Outcome {
                        next: o.next,
                        probability: o.probability,
                        seconds,
                        rewards: [
                            o.proc as u8 as f64,
                            o.attempt as u8 as f64,
                            o.active_seconds,
                        ],
                    })
                    .collect()
            })
            .unwrap();
            for (a, b) in exact.rates.into_iter().zip(reduced.rates) {
                assert!((a - b).abs() < 1e-10, "{a} {b} {dt}");
            }
            assert!(reduced.probabilities.len() < exact.probabilities.len());
        }
    }
}
