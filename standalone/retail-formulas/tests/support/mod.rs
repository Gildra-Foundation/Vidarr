use retail_combat::{Encounter, Phase};
use retail_formulas::fury::controlled::{
    rage::{RagePlan, Weapon},
    CombatStats,
};

pub fn control(row: &[f64], extra: &[(u32, u8)], native: bool) -> (Encounter, RagePlan) {
    let mask = row[0] as u8;
    let entries: Vec<_> = [112259, 112255, 112276, 112300, 112279, 112301]
        .into_iter()
        .enumerate()
        .filter(|(i, _)| mask & (1 << i) != 0)
        .map(|(_, id)| (id, 1))
        .chain(extra.iter().copied())
        .collect();
    let mut stats = CombatStats::probe();
    if row[2] > 0. {
        stats = stats.human_ratings([row[2]; 4]).unwrap();
    }
    let prepare = if native {
        RagePlan::default_control
    } else {
        RagePlan::execute_control
    };
    let model = prepare(
        stats,
        868.,
        [Weapon {
            speed_ms: 3600,
            average: 335.5,
        }; 2],
        &entries,
    )
    .unwrap();
    let duration = (row[1] * 1000.) as u64;
    let fight = Encounter::new(vec![Phase {
        duration,
        enemies: vec![1],
        moving: false,
        in_melee: true,
    }])
    .unwrap();
    (fight, model)
}
