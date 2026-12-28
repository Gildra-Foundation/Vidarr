//! Both bleeds keep their original tick phase. Rend is deterministic on
//! Whirlwind. A single Bloodthirst crit determines bonus rage, the new
//! Gushing Wound clock and the associated Enrage extension.
use super::{Action, Reward, Slayer};
use crate::fury::rotation::{rend::Clock, storm::berserk::Frame, Effect, Model, State};

impl Slayer {
    /// The fixed Slayer lattice advances by exactly one GCD, including
    /// on a refresh. Its bleed clocks can use integral microseconds.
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
        length_us: u64,
        [rend, gushing]: &mut [Clock; 2],
        result: &mut Reward,
    ) -> Clock {
        let terms_at = |us| {
            let time = 3 * us;
            let k = frame.map_or(0, |f| f.window.count(time));
            &self.levels[2 * usize::from(k) + usize::from(reck_left > time)]
        };
        let damage = |us: u64, ticks: [f64; 2], crit: Option<bool>| {
            effects
                .iter()
                .filter(|e| e.probability > 0. && crit.is_none_or(|x| e.blood_crit == x))
                .map(|e| e.probability * ticks[usize::from(e.enrage_thirds() > 3 * us)])
                .sum::<f64>()
        };
        if let Some(b) = self.levels[0].rend {
            if action == Some(Action::Whirlwind) {
                *rend = rend.apply(b.duration_us);
                result.rend_applications = 1.;
            }
            if *rend != Clock::default() {
                let (next, [amount, _, _]) = rend.reward(length_us, b.period_us, |us| {
                    let tick = terms_at(us).rend.expect("Rend at every stack");
                    damage(us, tick.damage, None) * model.periodic_factor(state, action, us)
                });
                *rend = next;
                result.rend = amount;
            }
        }
        let Some(b) = self.levels[0].gushing else {
            return Clock::default();
        };
        let check = matches!(action, Some(Action::Bloodthirst | Action::Bloodbath));
        if !check && *gushing == Clock::default() {
            return Clock::default();
        }
        // Condition on the SAME crit when integrating an old tick or
        // partial expiration. The weighted branches already sum to one.
        // ColdSteel.bleed includes Bloodborne throughout the maximum carry.
        let pay = |clock: Clock, crit| {
            clock.reward(length_us, b.period_us, |us| {
                let tick = terms_at(us).gushing.expect("Gushing Wound at every stack");
                damage(us, tick.damage, crit)
            })
        };
        let (next, [old, _, _]) = pay(*gushing, check.then_some(false));
        let refreshed = if check {
            let (after, [amount, _, _]) = pay(gushing.apply(b.duration_us), Some(true));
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
