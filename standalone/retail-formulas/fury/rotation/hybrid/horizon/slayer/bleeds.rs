//! Both bleeds keep their original tick phase. Rend is deterministic on
//! Whirlwind. A single Bloodthirst crit determines bonus rage, the new
//! Gushing Wound clock and the associated Enrage extension.
use super::{Action, Reward, Slayer};
use crate::fury::rotation::{rend::Clock, storm::berserk::Frame, Effect, Model, State};

impl Slayer {
    /// Length, clocks and all tick offsets are in thirds of a microsecond.
    /// A short wait can leave the next tick between whole microseconds.
    /// The return value is the successor on a Cold Steel crit. The
    /// caller selects it with the original physical outcome.
    pub(in crate::fury::rotation::hybrid::horizon) fn bleeds(
        &self,
        model: &Model,
        state: State,
        action: Option<Action>,
        effects: &[Effect; 4],
        frame: Option<Frame<'_>>,
        reck_left: u64,
        length: u64,
        [rend, gushing]: &mut [Clock; 2],
        result: &mut Reward,
        overwhelmed: impl Fn(u64) -> f64,
    ) -> Clock {
        let terms_at = |time| {
            let k = frame.map_or(0, |f| f.window.count(time));
            &self.levels[2 * usize::from(k) + usize::from(reck_left > time)]
        };
        let damage = |time: u64, ticks: [f64; 2], crit: Option<bool>| {
            effects
                .iter()
                .filter(|e| e.probability > 0. && crit.is_none_or(|x| e.blood_crit == x))
                .map(|e| e.probability * ticks[usize::from(e.enrage_thirds() > time)])
                .sum::<f64>()
                * overwhelmed(time)
        };
        let check = matches!(action, Some(Action::Bloodthirst | Action::Bloodbath));
        if let Some(b) = self.levels[0].rend {
            if action == Some(Action::Whirlwind) {
                *rend = rend.apply(3 * b.duration_us);
                result.rend_applications = 1.;
            }
            if *rend != Clock::default() {
                // Bloodborne's lattice age advances by 500 ms per GCD
                // third. Keep that fraction through the expiry comparison.
                let (duration, bonus) = model.blood.periodic(state.blood, check, |_| 0);
                let age = if check {
                    0
                } else {
                    u64::from(state.blood.periodic_age()) * self.unit / 500
                };
                let end = (3 * duration).saturating_sub(age);
                let (next, [amount, _, _]) = rend.reward(length, 3 * b.period_us, |time| {
                    let tick = terms_at(time).rend.expect("Rend at every stack");
                    damage(time, tick.damage, None) * if time < end { 1. + bonus } else { 1. }
                });
                *rend = next;
                result.rend = amount;
            }
        }
        let Some(b) = self.levels[0].gushing else {
            return Clock::default();
        };
        if !check && *gushing == Clock::default() {
            return Clock::default();
        }
        // Condition on the SAME crit when integrating an old tick or
        // partial expiration. The weighted branches already sum to one.
        // ColdSteel.bleed includes Bloodborne throughout the maximum carry.
        let pay = |clock: Clock, crit| {
            clock.reward(length, 3 * b.period_us, |time| {
                let tick = terms_at(time)
                    .gushing
                    .expect("Gushing Wound at every stack");
                damage(time, tick.damage, crit)
            })
        };
        let (next, [old, _, _]) = pay(*gushing, check.then_some(false));
        let refreshed = if check {
            let (after, [amount, _, _]) = pay(gushing.apply(3 * b.duration_us), Some(true));
            result.gushing_applications = effects
                .iter()
                .filter(|e| e.blood_crit)
                .map(|e| e.probability)
                .sum();
            result.gushing = old + amount;
            after
        } else {
            result.gushing = old;
            next
        };
        *gushing = next;
        refreshed
    }
}

#[test]
fn each_bleed_preserves_fractional_phase_and_reads_overwhelmed_at_each_tick() {
    use super::tests::{build, model};
    let horizon = model(&build(&[112271, 137472]));
    let law = horizon.slayer.as_ref().unwrap();
    let active = &horizon.phases[0].phases.up;
    let base = &law.levels[0];
    let mut effects = [Effect::default(); 4];
    effects[0] = Effect {
        probability: 1.,
        blood_crit: true,
        enrage: 1,
        enrage_pad: 1,
        ..Default::default()
    };
    for (slot, action, bleed) in [
        (0, Action::Whirlwind, base.rend.unwrap()),
        (1, Action::Bloodthirst, base.gushing.unwrap()),
    ] {
        let period = 3 * bleed.period_us;
        let mut clocks = [Clock::default(); 2];
        let mut start = Reward::default();
        let crit = law.bleeds(
            active,
            State::default(),
            Some(action),
            &effects,
            None,
            0,
            period - 1,
            &mut clocks,
            &mut start,
            |_| unreachable!(),
        );
        clocks[1] = crit;
        assert_eq!(start.rend + start.gushing, 0.);
        // The first tick has 1/3 us to go, with 2/3 us of Enrage left.
        // The second tick lands at the right boundary, after both buffs.
        let mut next = Reward::default();
        law.bleeds(
            active,
            State::default(),
            None,
            &effects,
            None,
            0,
            period + 1,
            &mut clocks,
            &mut next,
            |time| {
                assert!(time == 1 || time == period + 1);
                if time == 1 {
                    1.05
                } else {
                    1.
                }
            },
        );
        let amount = [next.rend, next.gushing][slot];
        let expected = 1.05 * bleed.damage[1] + bleed.damage[0];
        assert!((amount - expected).abs() < 1e-9 * expected);
    }
}
