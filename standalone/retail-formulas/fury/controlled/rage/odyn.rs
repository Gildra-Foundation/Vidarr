//! Single target. sc_warrior.cpp:5299-5396.
use super::super::Bleed;
use super::{spell, CombatStats, Ms, Part};
use retail_combat::periodic::ExtendedTicks;

pub(super) struct Plan {
    pub hits: [Part; 4],
    pub gain: f64,
    pub cooldown: Ms,
    pub rampage_reduction: Ms,
    pub bleed: Bleed,
}

impl Plan {
    pub fn prepare(stats: CombatStats, direct: f64) -> Result<Self, crate::Error> {
        let spell = spell(385059).unwrap();
        let hits =
            std::array::from_fn(|i| Part::prepare(&spell.effects[i], i % 2 == 1, stats, direct));
        let bleed = Bleed::prepare(hits[0].id, stats)?;
        let gain = &spell.effects[4];
        Ok(Self {
            hits,
            gain: gain.value / gain.divisor,
            rampage_reduction: 0,
            cooldown: spell.timing.cooldown_ms.unwrap(),
            bleed,
        })
    }

    pub fn start(&self) -> State {
        State {
            ready: 0,
            ticks: self.bleed.ticks.clone(),
        }
    }
}

pub(super) struct State {
    pub ready: Ms,
    pub ticks: ExtendedTicks,
}

#[test]
fn first_cast_matches_live_without_crits() {
    // At 14.930 s in the 120 s weapon-only trace (seed 12345) Enrage
    // refreshes before all four children and expires on the fourth tick.
    let stats = CombatStats::probe();
    let plan = Plan::prepare(stats, 0.7).unwrap();
    assert_eq!((plan.cooldown, plan.gain), (45000, 20.));
    let mastery = spell(76856).unwrap().effects[2].sp * stats.mastery_points / 100.;
    for (hit, amount) in plan
        .hits
        .iter()
        .zip([2474.472590, 1237.236295, 2474.472590, 1237.236295])
    {
        assert!((hit.base * (1. + mastery) - amount).abs() < 1e-5);
    }
    let mut state = plan.start();
    state.ticks.apply(14930).unwrap();
    for time in [15930, 16930, 17930, 18930] {
        assert!(state.ticks.consume(time).unwrap());
        let active = time < 18930;
        let expected = if active { 2516.702864 } else { 2263.222000 };
        assert!((plan.bleed.amount(f64::from(active), 0.) - expected).abs() < 1e-5);
    }
    assert!(state.ticks.next_tick().is_none());
}
