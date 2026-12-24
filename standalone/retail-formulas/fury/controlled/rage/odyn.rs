//! Per-cast area and bleed snapshot. sc_warrior.cpp:5299-5396.
use super::super::Bleed;
use super::{spell, CombatStats, Ms, Part};
use retail_combat::{area::Area, periodic::ExtendedTicks, Error, Unit};
use std::num::NonZeroUsize;

pub(super) struct Plan {
    area: Area,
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
            area: Area {
                soft_cap: NonZeroUsize::new(spell.effects[5].value as usize),
                full_targets: 0,
                split: false,
                max_enemies: NonZeroUsize::new(20).unwrap(),
            },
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
            secondary: Vec::new(),
            tick_scale: 1.,
        }
    }
}

pub(super) struct State {
    pub ready: Ms,
    pub ticks: ExtendedTicks,
    pub secondary: Vec<Unit>,
    pub tick_scale: f64,
}

impl State {
    // All enemies hit by one cast share a tick clock. New arrivals cannot
    // inherit an old application, and dead enemies are removed on phase change.
    pub fn apply(&mut self, plan: &Plan, now: Ms, targets: &[Unit]) -> Result<f64, Error> {
        let direct = plan.area.scale(targets.len())?.at(0);
        let capped = targets.len().min(plan.area.max_enemies.get());
        self.tick_scale = direct * targets.len() as f64 / capped as f64;
        self.secondary.clear();
        self.secondary.extend_from_slice(&targets[1..]);
        self.ticks.apply(now)?;
        Ok(direct)
    }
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

#[test]
fn odyn_snapshots_the_bleed_soft_cap_separately_from_direct_damage() {
    let plan = Plan::prepare(CombatStats::probe(), 0.7).unwrap();
    for n in [1, 8, 9, 20, 24] {
        let targets: Vec<_> = (1..=n).collect();
        let mut state = plan.start();
        let hit = state.apply(&plan, 0, &targets).unwrap();
        let capped = n.min(20) as f64;
        let tick = (8. / capped).sqrt().min(1.);
        assert!((state.tick_scale - tick).abs() < 1e-12);
        assert!((hit - tick * capped / n as f64).abs() < 1e-12);
        assert_eq!(state.secondary, targets[1..]);
    }
}
